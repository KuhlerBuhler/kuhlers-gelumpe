//! Windows 10 and 11, through the system's own Bluetooth interface. It has no L2CAP channels, so every line is one of gatt.rs.

use std::collections::BTreeMap;
use std::io;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use windows::core::{Error, GUID};
use windows::Devices::Bluetooth::Advertisement::{
    BluetoothLEAdvertisementReceivedEventArgs, BluetoothLEAdvertisementWatcher,
    BluetoothLEScanningMode,
};
use windows::Devices::Bluetooth::GenericAttributeProfile::{
    GattCharacteristic, GattCharacteristicProperties,
    GattClientCharacteristicConfigurationDescriptorValue, GattCommunicationStatus,
    GattDeviceService, GattLocalCharacteristic, GattLocalCharacteristicParameters,
    GattProtectionLevel, GattServiceProvider, GattServiceProviderAdvertisementStatus,
    GattServiceProviderAdvertisingParameters, GattSession, GattSubscribedClient,
    GattValueChangedEventArgs, GattWriteOption, GattWriteRequestedEventArgs,
};
use windows::Devices::Bluetooth::{
    BluetoothAdapter, BluetoothAddressType, BluetoothCacheMode, BluetoothConnectionStatus,
    BluetoothError, BluetoothLEDevice,
};
use windows::Devices::Radios::RadioState;
use windows::Foundation::TypedEventHandler;
use windows::Storage::Streams::{DataReader, DataWriter, IBuffer};

use super::gatt::{self, Inlet, Lines, Post, DOWN, NO_CHANNEL, UP};
use super::{card, read_card, Found, OnLink, Trouble, CARD, SERVICE};
use crate::nearby::inbox::clean_label;
use crate::nearby::secure::Link;

const ANSWER: Duration = Duration::from_secs(10);
/// A subscription can show up a moment after the first packet of its client.
const SUBSCRIBED: Duration = Duration::from_secs(2);
const START: Duration = Duration::from_secs(5);
const PAUSE: Duration = Duration::from_millis(20);
/// What GATT needs of each value.
const VALUE_HEAD: u16 = 3;

impl From<Error> for Trouble {
    fn from(e: Error) -> Self {
        Trouble::Other(e.to_string())
    }
}

fn failed(what: impl ToString) -> io::Error {
    io::Error::other(what.to_string())
}

fn uuid(id: u128) -> GUID {
    GUID::from_u128(id)
}

fn buffer(bytes: &[u8]) -> windows::core::Result<IBuffer> {
    let writer = DataWriter::new()?;
    writer.WriteBytes(bytes)?;
    writer.DetachBuffer()
}

fn bytes(buffer: &IBuffer) -> windows::core::Result<Vec<u8>> {
    let mut bytes = vec![0; buffer.Length()? as usize];
    DataReader::FromBuffer(buffer)?.ReadBytes(&mut bytes)?;
    Ok(bytes)
}

/// Bluetooth is there and switched on.
fn ready() -> Result<(), Trouble> {
    let on = || {
        let radio = BluetoothAdapter::GetDefaultAsync()?.join()?;
        radio.GetRadioAsync()?.join()?.State()
    };
    match on() {
        Ok(RadioState::On) => Ok(()),
        _ => Err(Trouble::Off),
    }
}

struct Seen {
    name: String,
    address: BluetoothAddressType,
    /// Advertises the service. The name comes in a packet of its own that does not say so.
    ours: bool,
}

/// Looks for other apps as long as it lives.
pub struct Look {
    watcher: BluetoothLEAdvertisementWatcher,
    seen: Arc<Mutex<BTreeMap<u64, Seen>>>,
}

fn note(
    seen: &Mutex<BTreeMap<u64, Seen>>,
    args: &BluetoothLEAdvertisementReceivedEventArgs,
) -> windows::core::Result<()> {
    let said = args.Advertisement()?;
    let name = clean_label(&said.LocalName()?.to_string());
    let ours = said.ServiceUuids()?.into_iter().any(|u| u == uuid(SERVICE));
    if !ours && name.is_empty() {
        return Ok(());
    }
    let address = args.BluetoothAddressType()?;
    let mut seen = seen.lock().expect("seen");
    let one = seen.entry(args.BluetoothAddress()?).or_insert(Seen {
        name: String::new(),
        address,
        ours: false,
    });
    one.ours |= ours;
    if !name.is_empty() {
        one.name = name;
    }
    Ok(())
}

impl Look {
    pub fn start() -> Result<Self, Trouble> {
        ready()?;
        let watcher = BluetoothLEAdvertisementWatcher::new()?;
        watcher.SetScanningMode(BluetoothLEScanningMode::Active)?;
        let seen: Arc<Mutex<BTreeMap<u64, Seen>>> = Arc::default();
        let list = seen.clone();
        watcher.Received(&TypedEventHandler::new(
            move |_, args: windows::core::Ref<BluetoothLEAdvertisementReceivedEventArgs>| {
                note(&list, args.ok()?)
            },
        ))?;
        watcher.Start()?;
        Ok(Self { watcher, seen })
    }

    pub fn seen(&self) -> Vec<Found> {
        let seen = self.seen.lock().expect("seen");
        let ours = seen.iter().filter(|(_, s)| s.ours);
        ours.map(|(at, s)| Found {
            id: format!("{at:012X}"),
            name: s.name.clone(),
        })
        .collect()
    }

    pub fn dial(&self, id: &str) -> Result<Link, Trouble> {
        let at = u64::from_str_radix(id, 16).map_err(|_| Trouble::Gone)?;
        let seen = self.seen.lock().expect("seen");
        let kind = seen.get(&at).ok_or(Trouble::Gone)?.address;
        drop(seen);
        // A running scan takes air time from the connection.
        let _ = self.watcher.Stop();
        let device =
            BluetoothLEDevice::FromBluetoothAddressWithBluetoothAddressTypeAsync(at, kind)?;
        // An empty answer: the system no longer hears the device.
        let device = device.join().map_err(|_| Trouble::Gone)?;
        let session = GattSession::FromDeviceIdAsync(&device.BluetoothDeviceId()?)?.join()?;
        session.SetMaintainConnection(true)?;
        let mut call = Call {
            device,
            session,
            service: None,
        };
        let fresh = BluetoothCacheMode::Uncached;
        let found = call
            .device
            .GetGattServicesForUuidWithCacheModeAsync(uuid(SERVICE), fresh)?;
        let found = found.join()?;
        reached(found.Status()?)?;
        let service = found.Services()?.into_iter().next().ok_or(Trouble::Gone)?;
        call.service = Some(service.clone());
        let part = |id: u128| -> Result<GattCharacteristic, Trouble> {
            let found = service.GetCharacteristicsForUuidWithCacheModeAsync(uuid(id), fresh)?;
            let found = found.join()?;
            reached(found.Status()?)?;
            let missing = || Trouble::Other("the other app has no GATT line".into());
            found
                .Characteristics()?
                .into_iter()
                .next()
                .ok_or_else(missing)
        };
        let said = part(CARD)?.ReadValueWithCacheModeAsync(fresh)?.join()?;
        reached(said.Status()?)?;
        read_card(&bytes(&said.Value()?)?).map_err(|e| Trouble::Other(e.to_string()))?;
        let (up, down) = (part(UP)?, part(DOWN)?);

        let inlet = Inlet::default();
        let into = inlet.clone();
        down.ValueChanged(&TypedEventHandler::new(
            move |_, args: windows::core::Ref<GattValueChangedEventArgs>| {
                into.feed(&bytes(&args.ok()?.CharacteristicValue()?)?);
                Ok(())
            },
        ))?;
        let gone = inlet.clone();
        call.device
            .ConnectionStatusChanged(&TypedEventHandler::new(
                move |device: windows::core::Ref<BluetoothLEDevice>, _| {
                    if device.ok()?.ConnectionStatus()? == BluetoothConnectionStatus::Disconnected {
                        gone.end();
                    }
                    Ok(())
                },
            ))?;
        let notify = GattClientCharacteristicConfigurationDescriptorValue::Notify;
        let asked = down.WriteClientCharacteristicConfigurationDescriptorAsync(notify)?;
        reached(asked.join()?)?;
        let room = call.session.MaxPduSize()?.saturating_sub(VALUE_HEAD) as usize;
        let post: Post = Box::new(move |packet| {
            // The handlers end with their objects, and the connection with the call.
            let _hold = (&call, &down);
            let option = GattWriteOption::WriteWithoutResponse;
            let sent =
                buffer(packet).and_then(|b| up.WriteValueWithOptionAsync(&b, option)?.join());
            match sent.map_err(failed)? {
                GattCommunicationStatus::Success => Ok(()),
                other => Err(failed(format!("write: {other:?}"))),
            }
        });
        gatt::call(&inlet, room, post, ANSWER).map_err(|_| Trouble::Gone)
    }
}

impl Drop for Look {
    fn drop(&mut self) {
        let _ = self.watcher.Stop();
    }
}

fn reached(status: GattCommunicationStatus) -> Result<(), Trouble> {
    match status {
        GattCommunicationStatus::Success => Ok(()),
        GattCommunicationStatus::Unreachable => Err(Trouble::Gone),
        other => Err(Trouble::Other(format!("GATT: {other:?}"))),
    }
}

/// Hangs up when it is dropped: Windows keeps a connection until everything that uses it is closed.
struct Call {
    device: BluetoothLEDevice,
    session: GattSession,
    service: Option<GattDeviceService>,
}

impl Drop for Call {
    fn drop(&mut self) {
        if let Some(service) = &self.service {
            let _ = service.Close();
        }
        let _ = self.session.Close();
        let _ = self.device.Close();
    }
}

/// Lets other apps find and connect to this one as long as it lives.
pub struct Door {
    provider: GattServiceProvider,
    /// False once Bluetooth was switched off: the system has then stopped the service.
    open: Arc<AtomicBool>,
}

impl Door {
    /// The computer advertises its own name: Windows has no way to give another one.
    pub fn open(_name: &str, on_link: OnLink) -> Result<Self, Trouble> {
        ready()?;
        let made = GattServiceProvider::CreateAsync(uuid(SERVICE))?.join()?;
        match made.Error()? {
            BluetoothError::Success => {}
            BluetoothError::RadioNotAvailable | BluetoothError::NotSupported => {
                return Err(Trouble::Off)
            }
            other => return Err(Trouble::Other(format!("service: {other:?}"))),
        }
        let provider = made.ServiceProvider()?;
        let service = provider.Service()?;
        let part = |id: u128, can: GattCharacteristicProperties, value: Option<&[u8]>| {
            let how = GattLocalCharacteristicParameters::new()?;
            how.SetCharacteristicProperties(can)?;
            how.SetReadProtectionLevel(GattProtectionLevel::Plain)?;
            how.SetWriteProtectionLevel(GattProtectionLevel::Plain)?;
            if let Some(value) = value {
                how.SetStaticValue(&buffer(value)?)?;
            }
            let made = service.CreateCharacteristicAsync(uuid(id), &how)?.join()?;
            made.Characteristic()
        };
        let (read, write, notify) = (
            GattCharacteristicProperties::Read,
            GattCharacteristicProperties::WriteWithoutResponse,
            GattCharacteristicProperties::Notify,
        );
        part(CARD, read, Some(&card(NO_CHANNEL)))?;
        let (up, down) = (part(UP, write, None)?, part(DOWN, notify, None)?);

        let (lines, on_link) = (Lines::default(), Arc::new(on_link));
        let (all, out) = (lines.clone(), down.clone());
        up.WriteRequested(&TypedEventHandler::new(
            move |_, args: windows::core::Ref<GattWriteRequestedEventArgs>| {
                let args = args.ok()?;
                let id = args.Session()?.DeviceId()?.Id()?.to_string();
                let deferral = args.GetDeferral()?;
                let packet = bytes(&args.GetRequestAsync()?.join()?.Value()?);
                deferral.Complete()?;
                let (down, client) = (out.clone(), id.clone());
                all.heard(&id, &packet?, &on_link, move || notifier(down, &client));
                Ok(())
            },
        ))?;
        down.SubscribedClientsChanged(&TypedEventHandler::new(
            move |down: windows::core::Ref<GattLocalCharacteristic>, _| {
                let clients = down.ok()?.SubscribedClients()?;
                let here: Vec<_> = clients
                    .into_iter()
                    .filter_map(|c| client_id(&c).ok())
                    .collect();
                lines.keep(|id| here.iter().any(|h| h == id));
                Ok(())
            },
        ))?;

        let open = Arc::new(AtomicBool::new(false));
        let flag = open.clone();
        provider.AdvertisementStatusChanged(&TypedEventHandler::new(
            move |provider: windows::core::Ref<GattServiceProvider>, _| {
                use GattServiceProviderAdvertisementStatus as Status;
                let started = [Status::Started, Status::StartedWithoutAllAdvertisementData];
                let now = provider.ok()?.AdvertisementStatus()?;
                flag.store(started.contains(&now), Ordering::SeqCst);
                Ok(())
            },
        ))?;
        let how = GattServiceProviderAdvertisingParameters::new()?;
        how.SetIsConnectable(true)?;
        how.SetIsDiscoverable(true)?;
        provider.StartAdvertisingWithParameters(&how)?;
        let door = Self { provider, open };
        // The system reports a start as broken off first and as started right after.
        if !within(START, || door.is_open()) {
            return Err(Trouble::Other("advertising did not start".into()));
        }
        Ok(door)
    }

    pub fn is_open(&self) -> bool {
        self.open.load(Ordering::SeqCst)
    }
}

impl Drop for Door {
    fn drop(&mut self) {
        let _ = self.provider.StopAdvertising();
    }
}

fn client_id(client: &GattSubscribedClient) -> windows::core::Result<String> {
    Ok(client.Session()?.DeviceId()?.Id()?.to_string())
}

fn notifier(down: GattLocalCharacteristic, id: &str) -> Option<Post> {
    let client = subscribed(&down, id)?;
    Some(Box::new(move |packet| {
        let sent = buffer(packet)
            .and_then(|b| {
                down.NotifyValueForSubscribedClientAsync(&b, &client)?
                    .join()
            })
            .and_then(|r| r.Status());
        match sent.map_err(failed)? {
            GattCommunicationStatus::Success => Ok(()),
            other => Err(failed(format!("notify: {other:?}"))),
        }
    }))
}

fn subscribed(down: &GattLocalCharacteristic, id: &str) -> Option<GattSubscribedClient> {
    let mut client = None;
    within(SUBSCRIBED, || {
        let clients = down.SubscribedClients().into_iter().flatten();
        client = clients
            .into_iter()
            .find(|c| client_id(c).is_ok_and(|c| c == id));
        client.is_some()
    });
    client
}

fn within(wait: Duration, mut done: impl FnMut() -> bool) -> bool {
    let end = Instant::now() + wait;
    loop {
        if done() {
            return true;
        }
        if Instant::now() >= end {
            return false;
        }
        thread::sleep(PAUSE);
    }
}
