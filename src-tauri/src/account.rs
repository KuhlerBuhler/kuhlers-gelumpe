use keyring_core::{api::CredentialStore, Entry};
use serde::{Deserialize, Serialize};
use std::sync::{Arc, Mutex};
use tauri::WebviewWindow;
use time::{format_description::well_known::Rfc3339, OffsetDateTime};

const SERVICE: &str = "de.kbproductions.gelumpe.account";
const ACCOUNT: &str = "discord-session";
static VAULT_LOCK: Mutex<()> = Mutex::new(());

type StorageResult<T> = Result<T, &'static str>;

#[derive(Clone, Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct SessionRecord {
    pub token: String,
    pub api_base: String,
    pub expires_at: String,
}

fn expiry(record: &SessionRecord) -> Option<i64> {
    if record.expires_at.len() > 40 {
        return None;
    }
    OffsetDateTime::parse(&record.expires_at, &Rfc3339)
        .ok()
        .map(|value| value.unix_timestamp())
}

fn validate(record: &SessionRecord) -> bool {
    if record.token.len() != 64
        || !record
            .token
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        || record.api_base.len() > 512
        || expiry(record).is_none()
    {
        return false;
    }
    let Ok(url) = tauri::Url::parse(&record.api_base) else {
        return false;
    };
    url.scheme() == "https"
        && url.host_str().is_some()
        && url.username().is_empty()
        && url.password().is_none()
        && url.path() == "/api/blechtribe"
        && url.query().is_none()
        && url.fragment().is_none()
}

fn authorized(label: &str, address: &str) -> bool {
    crate::midi::trusted_origin(label, address)
}

fn authorize(window: &WebviewWindow) -> StorageResult<()> {
    let url = window.url().map_err(|_| "not_authorized")?;
    if authorized(window.label(), url.as_str()) {
        Ok(())
    } else {
        Err("not_authorized")
    }
}

trait Vault {
    fn read(&self) -> StorageResult<Option<String>>;
    fn write(&self, value: &str) -> StorageResult<()>;
    fn clear(&self) -> StorageResult<()>;
}

struct NativeVault(Entry);
impl Vault for NativeVault {
    fn read(&self) -> StorageResult<Option<String>> {
        match self.0.get_password() {
            Ok(value) => Ok(Some(value)),
            Err(keyring_core::Error::NoEntry) => Ok(None),
            Err(_) => Err("secure_storage_unavailable"),
        }
    }
    fn write(&self, value: &str) -> StorageResult<()> {
        self.0
            .set_password(value)
            .map_err(|_| "secure_storage_unavailable")
    }
    fn clear(&self) -> StorageResult<()> {
        match self.0.delete_credential() {
            Ok(()) | Err(keyring_core::Error::NoEntry) => Ok(()),
            Err(_) => Err("secure_storage_unavailable"),
        }
    }
}

fn platform_store() -> keyring_core::Result<Arc<CredentialStore>> {
    #[cfg(target_os = "macos")]
    {
        Ok(apple_native_keyring_store::keychain::Store::new()?)
    }
    #[cfg(target_os = "windows")]
    {
        Ok(windows_native_keyring_store::Store::new()?)
    }
    #[cfg(target_os = "linux")]
    {
        Ok(dbus_secret_service_keyring_store::Store::new()?)
    }
    #[cfg(target_os = "android")]
    {
        // Tao initializes ndk-context from the Application before creating the webview.
        let config = std::collections::HashMap::from([
            ("name", "gelumpe-account"),
            ("filename", "gelumpe-account-credentials"),
        ]);
        Ok(android_native_keyring_store::Store::new_with_configuration(
            &config,
        )?)
    }
    #[cfg(not(any(
        target_os = "macos",
        target_os = "windows",
        target_os = "linux",
        target_os = "android"
    )))]
    {
        Err(keyring_core::Error::NotSupportedByStore(
            "unsupported platform".into(),
        ))
    }
}

fn with_vault<T>(operation: impl FnOnce(&dyn Vault) -> StorageResult<T>) -> StorageResult<T> {
    let _guard = VAULT_LOCK
        .lock()
        .map_err(|_| "secure_storage_unavailable")?;
    let store = platform_store().map_err(|_| "secure_storage_unavailable")?;
    let entry =
        Entry::new_in_store(&store, SERVICE, ACCOUNT).map_err(|_| "secure_storage_unavailable")?;
    operation(&NativeVault(entry))
}

fn load(vault: &dyn Vault, now: i64) -> StorageResult<Option<SessionRecord>> {
    let Some(value) = vault.read()? else {
        return Ok(None);
    };
    let record = if value.len() <= 2048 {
        serde_json::from_str::<SessionRecord>(&value).ok()
    } else {
        None
    };
    if let Some(record) =
        record.filter(|record| validate(record) && expiry(record).is_some_and(|end| end > now))
    {
        return Ok(Some(record));
    }
    vault.clear()?;
    Ok(None)
}

fn save(vault: &dyn Vault, record: &SessionRecord, now: i64) -> StorageResult<()> {
    if !validate(record) || expiry(record).is_none_or(|end| end <= now) {
        return Err("invalid_session_record");
    }
    let value = serde_json::to_string(record).map_err(|_| "invalid_session_record")?;
    vault.write(&value)
}

#[tauri::command]
pub async fn account_session_read(window: WebviewWindow) -> StorageResult<Option<SessionRecord>> {
    authorize(&window)?;
    tauri::async_runtime::spawn_blocking(|| {
        with_vault(|vault| load(vault, OffsetDateTime::now_utc().unix_timestamp()))
    })
    .await
    .map_err(|_| "secure_storage_unavailable")?
}

#[tauri::command]
pub async fn account_session_write(
    window: WebviewWindow,
    session: SessionRecord,
) -> StorageResult<()> {
    authorize(&window)?;
    tauri::async_runtime::spawn_blocking(move || {
        with_vault(|vault| save(vault, &session, OffsetDateTime::now_utc().unix_timestamp()))
    })
    .await
    .map_err(|_| "secure_storage_unavailable")?
}

#[tauri::command]
pub async fn account_session_clear(window: WebviewWindow) -> StorageResult<()> {
    authorize(&window)?;
    tauri::async_runtime::spawn_blocking(|| with_vault(|vault| vault.clear()))
        .await
        .map_err(|_| "secure_storage_unavailable")?
}
#[cfg(test)]
mod tests {
    use super::*;
    fn record() -> SessionRecord {
        SessionRecord {
            token: "a".repeat(64),
            api_base: "https://morgenschiss.de/api/blechtribe".into(),
            expires_at: "2027-01-01T00:00:00.000Z".into(),
        }
    }
    #[test]
    fn accepts_bounded_session_record() {
        assert!(validate(&record()));
    }
    #[test]
    fn rejects_invalid_credentials_and_api_paths() {
        for token in [
            "",
            "short",
            &"a".repeat(32),
            &"a".repeat(65),
            &"a".repeat(129),
            &" ".repeat(64),
            &"g".repeat(64),
            &"A".repeat(64),
            &"_".repeat(64),
        ] {
            let mut value = record();
            value.token = token.into();
            assert!(!validate(&value));
        }
        for api in [
            "http://morgenschiss.de/api/blechtribe",
            "https://user:pass@host/api/blechtribe",
            "https://host/other",
            "https://host/api/blechtribe?token=a",
            "https://host/api/blechtribe#x",
            "https://host/api/blechtribe/",
        ] {
            let mut value = record();
            value.api_base = api.into();
            assert!(!validate(&value));
        }
    }
    #[test]
    fn rejects_invalid_expiry_and_unknown_fields() {
        for expiry in ["", "tomorrow", "2027-99-99T00:00:00Z"] {
            let mut value = record();
            value.expires_at = expiry.into();
            assert!(!validate(&value));
        }
        let mut value = serde_json::to_value(record()).unwrap();
        value["permissions"] = serde_json::json!(["admin"]);
        assert!(serde_json::from_value::<SessionRecord>(value).is_err());
    }
    #[test]
    fn only_main_local_app_can_access_vault() {
        for url in [
            "tauri://localhost/index.html",
            "http://tauri.localhost/",
            "https://tauri.localhost/index.html#account",
        ] {
            assert!(authorized("main", url));
        }
        for (label, url) in [
            ("other", "tauri://localhost/"),
            ("main", "https://morgenschiss.de/"),
            ("main", "tauri://user@localhost/"),
            ("main", "http://localhost:8737/"),
            ("main", "https://tauri.localhost/remote.html"),
        ] {
            assert!(!authorized(label, url));
        }
    }
    #[derive(Default)]
    struct FakeVault {
        value: std::cell::RefCell<Option<String>>,
        unavailable: bool,
    }
    impl Vault for FakeVault {
        fn read(&self) -> StorageResult<Option<String>> {
            if self.unavailable {
                Err("secure_storage_unavailable")
            } else {
                Ok(self.value.borrow().clone())
            }
        }
        fn write(&self, value: &str) -> StorageResult<()> {
            if self.unavailable {
                return Err("secure_storage_unavailable");
            }
            *self.value.borrow_mut() = Some(value.into());
            Ok(())
        }
        fn clear(&self) -> StorageResult<()> {
            if self.unavailable {
                return Err("secure_storage_unavailable");
            }
            *self.value.borrow_mut() = None;
            Ok(())
        }
    }
    #[test]
    fn credential_roundtrip_only_restores_valid_record() {
        let vault = FakeVault::default();
        assert!(load(&vault, 0).unwrap().is_none());
        save(&vault, &record(), 0).unwrap();
        let restored = load(&vault, 0).unwrap().unwrap();
        assert!(restored == record());
        assert_eq!(
            serde_json::from_str::<serde_json::Value>(vault.value.borrow().as_ref().unwrap())
                .unwrap()
                .as_object()
                .unwrap()
                .len(),
            3
        );
        vault.clear().unwrap();
        vault.clear().unwrap();
        assert!(load(&vault, 0).unwrap().is_none());
    }
    #[test]
    fn expired_malformed_and_oversized_saved_records_are_removed() {
        let vault = FakeVault::default();
        for value in [
            "broken-json".into(),
            "a".repeat(2049),
            serde_json::to_string(&record()).unwrap(),
        ] {
            vault.write(&value).unwrap();
            assert!(load(&vault, 2_000_000_000).unwrap().is_none());
            assert!(vault.value.borrow().is_none());
        }
        let mut invalid = record();
        invalid.api_base = "http://host/api/blechtribe".into();
        vault
            .write(&serde_json::to_string(&invalid).unwrap())
            .unwrap();
        assert!(load(&vault, 0).unwrap().is_none());
        assert!(vault.value.borrow().is_none());
    }
    #[test]
    fn invalid_and_expired_writes_leave_existing_credential_untouched() {
        let vault = FakeVault::default();
        save(&vault, &record(), 0).unwrap();
        let mut invalid = record();
        invalid.token = "invalid".into();
        assert_eq!(save(&vault, &invalid, 0), Err("invalid_session_record"));
        assert_eq!(
            save(&vault, &record(), 2_000_000_000),
            Err("invalid_session_record")
        );
        assert!(load(&vault, 0).unwrap().unwrap() == record());
    }
    #[test]
    fn unavailable_vault_fails_closed() {
        let vault = FakeVault {
            unavailable: true,
            ..Default::default()
        };
        assert!(matches!(load(&vault, 0), Err("secure_storage_unavailable")));
        assert_eq!(
            save(&vault, &record(), 0),
            Err("secure_storage_unavailable")
        );
        assert_eq!(vault.clear(), Err("secure_storage_unavailable"));
    }
    #[test]
    fn keyring_adapter_uses_fixed_entry_and_redacts_store_errors() {
        let store: Arc<CredentialStore> = keyring_core::mock::Store::new().unwrap();
        let vault = NativeVault(Entry::new_in_store(&store, SERVICE, ACCOUNT).unwrap());
        assert_eq!(vault.read().unwrap(), None);
        vault.clear().unwrap();
        vault.write("credential-value").unwrap();
        assert_eq!(vault.read().unwrap().as_deref(), Some("credential-value"));
        let credential: &keyring_core::mock::Cred = vault.0.as_any().downcast_ref().unwrap();
        assert_eq!(credential.specifiers, (SERVICE.into(), ACCOUNT.into()));
        credential.set_error(keyring_core::Error::BadEncoding(
            b"credential-value".to_vec(),
        ));
        assert_eq!(vault.read(), Err("secure_storage_unavailable"));
        credential.set_error(keyring_core::Error::Invalid(
            "credential-value".into(),
            "sensitive detail".into(),
        ));
        assert_eq!(
            vault.write("replacement"),
            Err("secure_storage_unavailable")
        );
        credential.set_error(keyring_core::Error::Invalid(
            "credential-value".into(),
            "sensitive detail".into(),
        ));
        assert_eq!(vault.clear(), Err("secure_storage_unavailable"));
        assert_eq!(vault.read().unwrap().as_deref(), Some("credential-value"));
    }
}
