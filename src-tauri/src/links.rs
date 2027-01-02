//! The page's links that open in the browser instead of a window of this app.

use tauri::Url;

/// Pages that open in the browser instead of a window of this app: releases, donations, Korg's firmware downloads, Instagram for help.
pub fn outside(url: &Url) -> bool {
    url.scheme() == "https"
        && matches!(
            url.host_str(),
            Some("github.com")
                | Some("www.paypal.me")
                | Some("www.korg.com")
                | Some("www.instagram.com")
        )
}

#[cfg(test)]
mod tests {
    use super::outside;

    #[test]
    fn only_https_pages_of_the_list_are_outside() {
        for (address, expected) in [
            ("https://www.korg.com/us/support/", true),
            ("https://github.com/KuhlerBuhler/kuhlers-gelumpe", true),
            ("http://www.korg.com/us/support/", false),
            ("https://www.korg.com.example.org/", false),
            ("http://tauri.localhost/index.html", false),
        ] {
            assert_eq!(outside(&address.parse().unwrap()), expected, "{address}");
        }
    }
}
