//! macOS and Linux, through the blew library.

use std::any::Any;
use std::collections::BTreeMap;
use std::future::Future;
use std::io::{self, Read, Write};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Duration;

use blew::central::{CentralEvent, ScanFilter};
use blew::gatt::props::{AttributePermissions, CharacteristicProperties};
use blew::gatt::service::{GattCharacteristic, GattService};
use blew::peripheral::{AdvertisingConfig, LocalName, PeripheralStateEvent};
use blew::{BlewError, Central, DeviceId, Peripheral, Psm};
use tokio::io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt, ReadHalf, WriteHalf};
use tokio::runtime::{Builder, Runtime};
use tokio::sync::watch;
use tokio::task::JoinHandle;
use tokio_stream::StreamExt;
use uuid::Uuid;

use super::{card, read_card, Found, OnLink, Trouble, CARD, SERVICE};
use crate::nearby::inbox::clean_label;
use crate::nearby::secure::Link;

/// How long switched on Bluetooth may take to say so.
const READY: Duration = Duration::from_secs(20);
/// How long the system's question for the permission may stay open.
const ANSWER: Duration = Duration::from_secs(180);
const ASK_AGAIN: Duration = Duration::from_secs(1);
const DIAL: Duration = Duration::from_secs(20);
/// An advertisement has no room for more.
const NAME_BYTES: usize = 26;

fn runtime() -> &'static Runtime {
    static RUNTIME: OnceLock<Runtime> = OnceLock::new();
    RUNTIME.get_or_init(|| {
        Builder::new_multi_thread()
            .worker_threads(1)
            .enable_all()
            .thread_name("bluetooth")
            .build()
            .expect("bluetooth runtime")
    })
}

impl From<BlewError> for Trouble {
    fn from(e: BlewError) -> Self {
        match e {
            BlewError::AdapterNotFound
            | BlewError::NotPowered
            | BlewError::PermissionDenied
            | BlewError::Timeout => Trouble::Off,
            BlewError::DeviceNotFound(_)
            | BlewError::NotConnected(_)
            | BlewError::ConnectTimedOut(_)
            | BlewError::DisconnectedDuringOperation(_) => Trouble::Gone,
            other => Trouble::Other(other.to_string()),
        }
    }
}

/// What the person said to the system's question whether the app may use Bluetooth.
#[derive(Clone, Copy)]
#[cfg_attr(not(target_os = "macos"), allow(dead_code))]
enum Consent {
    Open,
    No,
    Yes,
}

#[cfg(target_os = "macos")]
fn consent() -> Consent {
    use objc2_core_bluetooth::{CBManager, CBManagerAuthorization};
    // SAFETY: a class method without arguments that reads a system setting.
    match unsafe { CBManager::authorization_class() } {
        CBManagerAuthorization::NotDetermined => Consent::Open,
        CBManagerAuthorization::AllowedAlways => Consent::Yes,
        _ => Consent::No,
    }
}

#[cfg(not(target_os = "macos"))]
fn consent() -> Consent {
    Consent::Yes
}

/// Waits for the person's answer first and only then for Bluetooth itself.
async fn until_ready<F>(
    consent: impl Fn() -> Consent,
    wait: impl Fn(Duration) -> F,
) -> Result<(), Trouble>
where
    F: Future<Output = Result<(), BlewError>>,
{
    for _ in 0..ANSWER.as_secs() / ASK_AGAIN.as_secs() {
        match consent() {
            Consent::Yes => return Ok(wait(READY).await?),
            Consent::No => return Err(Trouble::Off),
            Consent::Open => match wait(ASK_AGAIN).await {
                Err(BlewError::Timeout) => {}
                other => return Ok(other?),
            },
        }
    }
    Err(Trouble::Off)
}

/// Looks for other apps as long as it lives.
pub struct Look {
    central: Arc<Central>,
    seen: Arc<Mutex<BTreeMap<String, Found>>>,
    task: JoinHandle<()>,
}

impl Look {
    pub fn start() -> Result<Self, Trouble> {
        runtime().block_on(async {
            let central: Arc<Central> = Arc::new(Central::new().await?);
            until_ready(consent, |t| central.wait_ready(t)).await?;
            let mut events = central.events();
            let filter = ScanFilter {
                services: vec![Uuid::from_u128(SERVICE)],
                ..Default::default()
            };
            central.start_scan(filter).await?;
            let seen: Arc<Mutex<BTreeMap<String, Found>>> = Arc::default();
            let list = seen.clone();
            let task = tokio::spawn(async move {
                while let Some(event) = events.next().await {
                    let CentralEvent::DeviceDiscovered(device) = event else {
                        continue;
                    };
                    // BlueZ also reports devices it remembers from before.
                    if !device.services.contains(&Uuid::from_u128(SERVICE)) {
                        continue;
                    }
                    let id = device.id.to_string();
                    let name = clean_label(device.name.as_deref().unwrap_or_default());
                    let mut list = list.lock().expect("seen");
                    // The name comes in a packet of its own, often later than the first one.
                    if !name.is_empty() || !list.contains_key(&id) {
                        list.insert(id.clone(), Found { id, name });
                    }
                }
            });
            Ok(Self {
                central,
                seen,
                task,
            })
        })
    }

    pub fn seen(&self) -> Vec<Found> {
        self.seen.lock().expect("seen").values().cloned().collect()
    }

    pub fn dial(&self, id: &str) -> Result<Link, Trouble> {
        let (central, device) = (self.central.clone(), DeviceId::from(id));
        let connected = Connected {
            central: central.clone(),
            device: device.clone(),
        };
        let open = async {
            // A running scan takes air time from the connection.
            let _ = central.stop_scan().await;
            central.connect(&device).await?;
            central.discover_services(&device).await?;
            let card = central
                .read_characteristic(&device, Uuid::from_u128(CARD))
                .await?;
            let psm = read_card(&card).map_err(|e| Trouble::Other(e.to_string()))?;
            Ok(central.open_l2cap_channel(&device, Psm(psm)).await?)
        };
        let channel = runtime()
            .block_on(async { tokio::time::timeout(DIAL, open).await })
            .unwrap_or(Err(Trouble::Gone))?;
        Ok(blocking(channel, Arc::new(connected)))
    }
}

impl Drop for Look {
    fn drop(&mut self) {
        self.task.abort();
        let central = self.central.clone();
        runtime().spawn(async move { central.stop_scan().await });
    }
}

/// Hangs up when the last user of the connection is gone.
struct Connected {
    central: Arc<Central>,
    device: DeviceId,
}

impl Drop for Connected {
    fn drop(&mut self) {
        let (central, device) = (self.central.clone(), self.device.clone());
        runtime().spawn(async move { central.disconnect(&device).await });
    }
}

/// Lets other apps find and connect to this one as long as it lives.
pub struct Door {
    peripheral: Arc<Peripheral>,
    /// False once Bluetooth was switched off: the system has then forgotten the service.
    open: Arc<AtomicBool>,
    task: JoinHandle<()>,
}

impl Door {
    pub fn open(name: &str, on_link: OnLink) -> Result<Self, Trouble> {
        runtime().block_on(async {
            let peripheral: Arc<Peripheral> = Arc::new(Peripheral::new().await?);
            until_ready(consent, |t| peripheral.wait_ready(t)).await?;
            let (psm, channels) = peripheral.l2cap_listener().await?;
            let mut channels = Box::pin(channels);
            peripheral
                .add_service(&GattService {
                    uuid: Uuid::from_u128(SERVICE),
                    primary: true,
                    characteristics: vec![GattCharacteristic {
                        uuid: Uuid::from_u128(CARD),
                        properties: CharacteristicProperties::READ,
                        permissions: AttributePermissions::READ,
                        value: card(psm.value()),
                        descriptors: vec![],
                    }],
                })
                .await?;
            peripheral
                .start_advertising(&AdvertisingConfig {
                    local_name: LocalName::Temporary(shorten(name, NAME_BYTES).into()),
                    service_uuids: vec![Uuid::from_u128(SERVICE)],
                })
                .await?;
            let open = Arc::new(AtomicBool::new(true));
            let (flag, mut events) = (open.clone(), peripheral.state_events());
            let task = tokio::spawn(async move {
                loop {
                    tokio::select! {
                        next = channels.next() => match next {
                            Some(Ok((_, channel))) => on_link(blocking(channel, Arc::new(()))),
                            Some(Err(_)) => {}
                            None => break,
                        },
                        event = events.next() => match event {
                            Some(PeripheralStateEvent::AdapterStateChanged { powered: false }) | None => break,
                            Some(_) => {}
                        },
                    }
                }
                flag.store(false, Ordering::SeqCst);
            });
            Ok(Self {
                peripheral,
                open,
                task,
            })
        })
    }

    pub fn is_open(&self) -> bool {
        self.open.load(Ordering::SeqCst)
    }
}

impl Drop for Door {
    fn drop(&mut self) {
        self.task.abort();
        let peripheral = self.peripheral.clone();
        runtime().spawn(async move { peripheral.stop_advertising().await });
    }
}

pub(crate) fn shorten(name: &str, bytes: usize) -> &str {
    let mut end = name.len().min(bytes);
    while !name.is_char_boundary(end) {
        end -= 1;
    }
    &name[..end]
}

/// One half of a channel for a thread that blocks on it. `hold` stays alive until both halves are gone.
struct Half<T> {
    io: T,
    cut: watch::Receiver<bool>,
    _hold: Arc<dyn Any + Send + Sync>,
}

impl<T> Half<T> {
    /// Waits for the work or the cut, whichever comes first.
    fn until_cut<R>(
        cut: &mut watch::Receiver<bool>,
        work: impl Future<Output = io::Result<R>>,
    ) -> io::Result<R> {
        runtime().block_on(async {
            tokio::select! {
                biased;
                _ = cut.wait_for(|cut| *cut) => Err(io::ErrorKind::BrokenPipe.into()),
                done = work => done,
            }
        })
    }
}

impl<S: AsyncRead> Read for Half<ReadHalf<S>> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        Self::until_cut(&mut self.cut, self.io.read(buf))
    }
}

impl<S: AsyncWrite> Write for Half<WriteHalf<S>> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        Self::until_cut(&mut self.cut, self.io.write(buf))
    }

    fn flush(&mut self) -> io::Result<()> {
        Self::until_cut(&mut self.cut, self.io.flush())
    }
}

/// A channel as the session wants it.
pub(crate) fn blocking<S>(channel: S, hold: Arc<dyn Any + Send + Sync>) -> Link
where
    S: AsyncRead + AsyncWrite + Send + 'static,
{
    let (reader, writer) = tokio::io::split(channel);
    let (cutter, cut) = watch::channel(false);
    Link {
        reader: Box::new(Half {
            io: reader,
            cut: cut.clone(),
            _hold: hold.clone(),
        }),
        writer: Box::new(Half {
            io: writer,
            cut,
            _hold: hold,
        }),
        close: Arc::new(move || {
            cutter.send_replace(true);
        }),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::{Cell, RefCell};

    fn asked(answers: &[Consent]) -> (Result<(), Trouble>, Vec<Duration>) {
        let (next, waits) = (Cell::new(0), RefCell::new(vec![]));
        let consent = || {
            let i = next.replace(next.get() + 1);
            answers[i.min(answers.len() - 1)]
        };
        let result = runtime().block_on(until_ready(consent, |t| {
            waits.borrow_mut().push(t);
            let on = t == READY;
            async move { on.then_some(()).ok_or(BlewError::Timeout) }
        }));
        (result, waits.into_inner())
    }

    #[test]
    fn an_open_question_for_bluetooth_is_waited_for() {
        let late = [vec![Consent::Open; 60], vec![Consent::Yes]].concat();
        let (result, waits) = asked(&late);
        assert!(result.is_ok());
        assert_eq!(waits.len(), 61);

        let (result, waits) = asked(&[Consent::Open, Consent::No]);
        assert!(matches!(result, Err(Trouble::Off)));
        assert_eq!(waits, [ASK_AGAIN]);

        let (result, waits) = asked(&[Consent::Open]);
        assert!(matches!(result, Err(Trouble::Off)));
        assert_eq!(waits.len(), 180);
    }
}
