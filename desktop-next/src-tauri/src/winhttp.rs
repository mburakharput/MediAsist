//! Minimal, bounded Win32 `winhttp.dll` HTTPS client for allowlisted hosts
//! (TVmaze, OMDb, GitHub Releases). Zero external Cargo dependencies.
#![cfg(windows)]

use std::{ffi::OsStr, os::windows::ffi::OsStrExt, ptr};

type HInternet = *mut core::ffi::c_void;

const WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY: u32 = 4;
const WINHTTP_FLAG_SECURE: u32 = 0x0080_0000;
const WINHTTP_ADDREQ_FLAG_ADD_REPLACE: u32 = 0xA000_0000;
const WINHTTP_QUERY_STATUS_CODE_NUMBER: u32 = 19 | 0x2000_0000;
const INTERNET_DEFAULT_HTTPS_PORT: u16 = 443;
const WINHTTP_OPTION_REDIRECT_POLICY: u32 = 88;
const WINHTTP_OPTION_REDIRECT_POLICY_NEVER: u32 = 0;
const WINHTTP_QUERY_LOCATION: u32 = 33;

#[link(name = "winhttp")]
unsafe extern "system" {
    fn WinHttpOpen(
        agent: *const u16,
        access_type: u32,
        proxy: *const u16,
        proxy_bypass: *const u16,
        flags: u32,
    ) -> HInternet;
    fn WinHttpSetTimeouts(
        internet: HInternet,
        resolve_ms: i32,
        connect_ms: i32,
        send_ms: i32,
        receive_ms: i32,
    ) -> i32;
    fn WinHttpConnect(
        session: HInternet,
        server_name: *const u16,
        server_port: u16,
        reserved: u32,
    ) -> HInternet;
    fn WinHttpOpenRequest(
        connect: HInternet,
        verb: *const u16,
        object_name: *const u16,
        version: *const u16,
        referrer: *const u16,
        accept_types: *const *const u16,
        flags: u32,
    ) -> HInternet;
    fn WinHttpAddRequestHeaders(
        request: HInternet,
        headers: *const u16,
        headers_len: u32,
        modifiers: u32,
    ) -> i32;
    fn WinHttpSendRequest(
        request: HInternet,
        headers: *const u16,
        headers_len: u32,
        optional: *const core::ffi::c_void,
        optional_len: u32,
        total_len: u32,
        context: usize,
    ) -> i32;
    fn WinHttpReceiveResponse(request: HInternet, reserved: *mut core::ffi::c_void) -> i32;
    fn WinHttpQueryHeaders(
        request: HInternet,
        info_level: u32,
        name: *const u16,
        buffer: *mut core::ffi::c_void,
        buffer_len: *mut u32,
        index: *mut u32,
    ) -> i32;
    fn WinHttpSetOption(internet: HInternet, option: u32, buffer: *const core::ffi::c_void, buffer_len: u32) -> i32;
    fn WinHttpReadData(
        request: HInternet,
        buffer: *mut u8,
        bytes_to_read: u32,
        bytes_read: *mut u32,
    ) -> i32;
    fn WinHttpCloseHandle(internet: HInternet) -> i32;
}

struct Handle(HInternet);

impl Drop for Handle {
    fn drop(&mut self) {
        if !self.0.is_null() {
            unsafe {
                let _ = WinHttpCloseHandle(self.0);
            }
        }
    }
}

fn wide_null(text: &str) -> Vec<u16> {
    let mut out: Vec<u16> = OsStr::new(text).encode_wide().collect();
    out.push(0);
    out
}

pub struct HttpResponse {
    pub status: u16,
    pub body: Vec<u8>,
}

fn parse_https_url<'a>(url: &'a str, allowed_hosts: &[&str]) -> Result<(&'a str, &'a str), String> {
    if url.bytes().any(|b| b.is_ascii_control() || b == b' ' || b == b'\\') {
        return Err("Geçersiz HTTPS adresi.".into());
    }
    let rest = url
        .strip_prefix("https://")
        .ok_or_else(|| "Yalnız HTTPS adresleri desteklenir.".to_owned())?;
    let (authority, path_and_query) = match rest.find('/') {
        Some(idx) => (&rest[..idx], &rest[idx..]),
        None => (rest, "/"),
    };
    if authority.is_empty() || authority.contains('@') {
        return Err("Geçersiz sunucu adresi.".to_owned());
    }
    let host = match authority.split_once(':') {
        Some((h, "443")) => h,
        Some(_) => return Err("Standart dışı HTTPS bağlantı noktası reddedildi.".to_owned()),
        None => authority,
    };
    if !allowed_hosts
        .iter()
        .any(|allowed| host.eq_ignore_ascii_case(allowed))
    {
        return Err(format!("İzin verilmeyen sunucu: {host}"));
    }
    Ok((host, path_and_query))
}

pub fn https_get(
    url: &str,
    allowed_hosts: &[&str],
    extra_headers: &[(&str, &str)],
    timeout_ms: i32,
    max_bytes: usize,
) -> Result<HttpResponse, String> {
    https_request("GET", url, allowed_hosts, extra_headers, None, timeout_ms, max_bytes)
}

pub fn https_post(
    url: &str,
    allowed_hosts: &[&str],
    extra_headers: &[(&str, &str)],
    body_bytes: &[u8],
    timeout_ms: i32,
    max_bytes: usize,
) -> Result<HttpResponse, String> {
    https_request(
        "POST",
        url,
        allowed_hosts,
        extra_headers,
        Some(body_bytes),
        timeout_ms,
        max_bytes,
    )
}

pub fn https_request(
    method: &str,
    url: &str,
    allowed_hosts: &[&str],
    extra_headers: &[(&str, &str)],
    request_body: Option<&[u8]>,
    timeout_ms: i32,
    max_bytes: usize,
) -> Result<HttpResponse, String> {
    let mut body = Vec::new();
    let (status, _) = request_into(method, url, allowed_hosts, extra_headers, request_body, timeout_ms,
        max_bytes as u64, false, |chunk| { body.extend_from_slice(chunk); Ok(()) })?;
    Ok(HttpResponse { status, body })
}

/// GitHub update requests follow at most five explicit HTTPS redirects. Each hop
/// must match the allowlist; no response body is consumed for redirects/errors.
pub fn https_get_strict(
    url: &str, allowed_hosts: &[&str], extra_headers: &[(&str, &str)], timeout_ms: i32,
    max_bytes: usize,
) -> Result<HttpResponse, String> {
    let mut body = Vec::new();
    let status = https_get_strict_into(url, allowed_hosts, extra_headers, timeout_ms, max_bytes as u64,
        |chunk| { body.extend_from_slice(chunk); Ok(()) })?;
    Ok(HttpResponse { status, body })
}

pub fn https_get_strict_into(
    url: &str, allowed_hosts: &[&str], extra_headers: &[(&str, &str)], timeout_ms: i32,
    max_bytes: u64, mut consume: impl FnMut(&[u8]) -> Result<(), String>,
) -> Result<u16, String> {
    let mut current = url.to_owned();
    for _ in 0..=5 {
        let (status, location) = request_into("GET", &current, allowed_hosts, extra_headers, None,
            timeout_ms, max_bytes, true, &mut consume)?;
        if let Some(next) = location {
            parse_https_url(&next, allowed_hosts)?;
            current = next;
        } else { return Ok(status); }
    }
    Err("Güncelleme yönlendirme sınırı aşıldı.".into())
}

fn request_into(
    method: &str, url: &str, allowed_hosts: &[&str], extra_headers: &[(&str, &str)],
    request_body: Option<&[u8]>, timeout_ms: i32, max_bytes: u64, strict: bool,
    mut consume: impl FnMut(&[u8]) -> Result<(), String>,
) -> Result<(u16, Option<String>), String> {
    let (host, path_and_query) = parse_https_url(url, allowed_hosts)?;
    let agent = wide_null("MediAsist/1.0");
    let session = Handle(unsafe {
        WinHttpOpen(
            agent.as_ptr(),
            WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY,
            ptr::null(),
            ptr::null(),
            0,
        )
    });
    if session.0.is_null() {
        return Err("WinHTTP oturumu başlatılamadı.".to_owned());
    }
    unsafe {
        let _ = WinHttpSetTimeouts(
            session.0,
            timeout_ms,
            timeout_ms,
            timeout_ms,
            timeout_ms,
        );
    }

    let host_w = wide_null(host);
    let conn = Handle(unsafe {
        WinHttpConnect(session.0, host_w.as_ptr(), INTERNET_DEFAULT_HTTPS_PORT, 0)
    });
    if conn.0.is_null() {
        return Err("Sunucu bağlantısı hazırlanamadı.".to_owned());
    }

    let verb_w = wide_null(method);
    let obj_w = wide_null(path_and_query);
    let req = Handle(unsafe {
        WinHttpOpenRequest(
            conn.0,
            verb_w.as_ptr(),
            obj_w.as_ptr(),
            ptr::null(),
            ptr::null(),
            ptr::null(),
            WINHTTP_FLAG_SECURE,
        )
    });
    if req.0.is_null() {
        return Err("HTTPS isteği oluşturulamadı.".to_owned());
    }

    if strict {
        let policy = WINHTTP_OPTION_REDIRECT_POLICY_NEVER;
        let ok = unsafe { WinHttpSetOption(req.0, WINHTTP_OPTION_REDIRECT_POLICY,
            (&policy as *const u32).cast(), std::mem::size_of::<u32>() as u32) };
        if ok == 0 { return Err("HTTPS yönlendirme güvenliği ayarlanamadı.".into()); }
    }
    for &(name, value) in extra_headers {
        if name.contains(['\r', '\n']) || value.contains(['\r', '\n']) {
            return Err("Geçersiz HTTP başlığı.".to_owned());
        }
        let line = wide_null(&format!("{name}: {value}\r\n"));
        let ok = unsafe {
            WinHttpAddRequestHeaders(
                req.0,
                line.as_ptr(),
                (line.len() - 1) as u32,
                WINHTTP_ADDREQ_FLAG_ADD_REPLACE,
            )
        };
        if ok == 0 {
            return Err("HTTP başlığı eklenemedi.".to_owned());
        }
    }

    let (opt_ptr, opt_len) = match request_body {
        Some(bytes) if !bytes.is_empty() => {
            let len = u32::try_from(bytes.len()).map_err(|_| "İstek gövdesi çok büyük.".to_owned())?;
            (bytes.as_ptr().cast(), len)
        }
        _ => (ptr::null(), 0),
    };
    let sent = unsafe { WinHttpSendRequest(req.0, ptr::null(), 0, opt_ptr, opt_len, opt_len, 0) };
    if sent == 0 {
        return Err("Ağ bağlantısı kurulamadı.".to_owned());
    }
    let received = unsafe { WinHttpReceiveResponse(req.0, ptr::null_mut()) };
    if received == 0 {
        return Err("Sunucudan yanıt alınamadı.".to_owned());
    }

    let mut status_code: u32 = 0;
    let mut status_len = std::mem::size_of::<u32>() as u32;
    let queried = unsafe {
        WinHttpQueryHeaders(
            req.0,
            WINHTTP_QUERY_STATUS_CODE_NUMBER,
            ptr::null(),
            (&raw mut status_code).cast(),
            &raw mut status_len,
            ptr::null_mut(),
        )
    };
    if queried == 0 {
        return Err("HTTP durum kodu okunamadı.".to_owned());
    }

    if strict && matches!(status_code, 301 | 302 | 303 | 307 | 308) {
        // Fixed bounded UTF-16 buffer, including the NUL terminator.
        let mut location = vec![0u16; 16_384];
        let mut len = (location.len() * 2) as u32;
        let ok = unsafe { WinHttpQueryHeaders(req.0, WINHTTP_QUERY_LOCATION, ptr::null(),
            location.as_mut_ptr().cast(), &mut len, ptr::null_mut()) };
        if ok == 0 || len % 2 != 0 || len as usize > location.len() * 2 {
            return Err("Güncelleme yönlendirme adresi okunamadı.".into());
        }
        let end = location.iter().position(|&c| c == 0).unwrap_or(len as usize / 2);
        let next = String::from_utf16(&location[..end]).map_err(|_| "Geçersiz yönlendirme adresi.".to_owned())?;
        return Ok((status_code as u16, Some(next)));
    }
    if strict && status_code != 200 { return Ok((status_code as u16, None)); }
    let mut total = 0u64;
    let mut chunk = [0u8; 8192];
    loop {
        let mut read_bytes: u32 = 0;
        let ok = unsafe { WinHttpReadData(req.0, chunk.as_mut_ptr(), chunk.len() as u32, &raw mut read_bytes) };
        if ok == 0 { return Err("Yanıt gövdesi okunamadı.".to_owned()); }
        if read_bytes == 0 { break; }
        total = total.checked_add(u64::from(read_bytes)).ok_or("Yanıt boyutu geçersiz.")?;
        if total > max_bytes || read_bytes as usize > chunk.len() { return Err("Yanıt boyutu izin verilen sınırı aşıyor.".to_owned()); }
        consume(&chunk[..read_bytes as usize])?;
    }
    Ok((status_code as u16, None))
}

pub fn url_encode_component(input: &str) -> String {
    let mut out = String::with_capacity(input.len() * 2);
    for b in input.bytes() {
        if b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b'~') {
            out.push(b as char);
        } else if b == b' ' {
            out.push_str("%20");
        } else {
            out.push_str(&format!("%{b:02X}"));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn enforces_https_and_host_allowlist() {
        assert!(parse_https_url("https://api.tvmaze.com/search/shows?q=test", &["api.tvmaze.com"]).is_ok());
        assert!(parse_https_url("http://api.tvmaze.com/search/shows", &["api.tvmaze.com"]).is_err());
        assert!(parse_https_url("https://evil.example.com/search", &["api.tvmaze.com"]).is_err());
        assert!(parse_https_url("https://user@api.tvmaze.com/search", &["api.tvmaze.com"]).is_err());
        assert_eq!(url_encode_component("Game of Thrones"), "Game%20of%20Thrones");
    }
}
