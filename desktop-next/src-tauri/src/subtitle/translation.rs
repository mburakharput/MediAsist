//! Session-memory-only subtitle translation connection (`docs/CEVIRI_BAGLANTISI.md`).
//! Credentials are held strictly in process RAM for the active session, never written to
//! disk, settings JSON, logs, or environment variables, and cleared immediately on request.
#![cfg(windows)]

use super::model::Cue;
use crate::winhttp::{https_get, https_post, url_encode_component};
use std::sync::{Mutex, OnceLock};

static GEMINI_MODEL_CACHE: OnceLock<Mutex<Vec<String>>> = OnceLock::new();

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TranslationProvider {
    Gemini,
    MicrosoftTranslator,
    #[serde(rename = "deepl")]
    DeepL,
}

struct SessionCredentials {
    provider: TranslationProvider,
    api_key: String,
    region: Option<String>,
}

impl Drop for SessionCredentials {
    fn drop(&mut self) {
        // Overwrite secret bytes in memory on drop
        unsafe {
            for b in self.api_key.as_bytes_mut() {
                std::ptr::write_volatile(b, 0);
            }
        }
    }
}

#[derive(Default)]
pub struct TranslationSessionState {
    active: Mutex<Option<SessionCredentials>>,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TranslationSessionStatusDto {
    pub active: bool,
    pub provider: Option<TranslationProvider>,
    pub has_region: bool,
}

impl TranslationSessionState {
    pub fn status(&self) -> Result<TranslationSessionStatusDto, String> {
        let guard = self
            .active
            .lock()
            .map_err(|_| "Çeviri oturumu okunamadı.".to_owned())?;
        Ok(match guard.as_ref() {
            Some(creds) => TranslationSessionStatusDto {
                active: true,
                provider: Some(creds.provider),
                has_region: creds.region.as_ref().is_some_and(|r| !r.is_empty()),
            },
            None => TranslationSessionStatusDto {
                active: false,
                provider: None,
                has_region: false,
            },
        })
    }

    pub fn set_session_key(
        &self,
        provider: TranslationProvider,
        api_key: &str,
        region: Option<&str>,
    ) -> Result<TranslationSessionStatusDto, String> {
        let trimmed = api_key.trim();
        if trimmed.len() < 8 || trimmed.len() > 256 || trimmed.chars().any(char::is_whitespace) {
            return Err("Geçerli bir API anahtarı girin (boşluk içeremez).".to_owned());
        }
        let clean_region = region
            .map(str::trim)
            .filter(|r| !r.is_empty())
            .map(|r| {
                if r.len() > 64 || !r.chars().all(|c| c.is_ascii_alphanumeric() || c == '-') {
                    Err("Bölge kodu yalnız harf, rakam ve tire içerebilir.".to_owned())
                } else {
                    Ok(r.to_owned())
                }
            })
            .transpose()?;

        let mut guard = self
            .active
            .lock()
            .map_err(|_| "Çeviri oturumu güncellenemedi.".to_owned())?;
        *guard = Some(SessionCredentials {
            provider,
            api_key: trimmed.to_owned(),
            region: clean_region,
        });
        drop(guard);
        self.status()
    }

    pub fn clear(&self) -> Result<TranslationSessionStatusDto, String> {
        let mut guard = self
            .active
            .lock()
            .map_err(|_| "Çeviri oturumu temizlenemedi.".to_owned())?;
        *guard = None;
        drop(guard);
        self.status()
    }

    pub fn translate_cues(
        &self,
        cues: &[Cue],
        indices: &[usize],
        target_lang: &str,
    ) -> Result<Vec<Cue>, String> {
        if indices.is_empty() {
            return Err("Çevrilecek en az bir satır seçin.".to_owned());
        }
        if indices.len() > 25 {
            return Err("Tek seferde en fazla 25 satır çevrilebilir.".to_owned());
        }
        let (provider, api_key, region) = {
            let guard = self
                .active
                .lock()
                .map_err(|_| "Çeviri oturumu okunamadı.".to_owned())?;
            let Some(creds) = guard.as_ref() else {
                return Err("Önce Çeviri penceresinden bir oturum anahtarı etkinleştirin.".to_owned());
            };
            (creds.provider, creds.api_key.clone(), creds.region.clone())
        };

        let mut selected_texts = Vec::with_capacity(indices.len());
        for &idx in indices {
            let cue = cues
                .get(idx)
                .ok_or_else(|| "Seçili satır dizini geçersiz.".to_owned())?;
            selected_texts.push(cue.text.clone());
        }

        let translated = match provider {
            TranslationProvider::MicrosoftTranslator => {
                translate_via_microsoft(&api_key, region.as_deref(), &selected_texts, target_lang)?
            }
            TranslationProvider::Gemini => {
                translate_via_gemini(&api_key, &selected_texts, target_lang)?
            }
            TranslationProvider::DeepL => {
                translate_via_deepl(&api_key, &selected_texts, target_lang)?
            }
        };

        if translated.len() != indices.len() {
            return Err("Çeviri sağlayıcısı beklenen satır sayısında yanıt döndürmedi.".to_owned());
        }

        let mut updated = cues.to_vec();
        for (&idx, text) in indices.iter().zip(translated) {
            if let Some(slot) = updated.get_mut(idx) {
                slot.text = text;
            }
        }
        Ok(updated)
    }
}

fn translate_via_deepl(
    api_key: &str,
    texts: &[String],
    target_lang: &str,
) -> Result<Vec<String>, String> {
    let trimmed_key = api_key.trim();
    let is_free = trimmed_key.ends_with(":fx");
    let host = if is_free { "api-free.deepl.com" } else { "api.deepl.com" };
    let url = format!("https://{host}/v2/translate");
    let norm_lang = match target_lang.trim().to_ascii_lowercase().as_str() {
        "" | "tr" | "tur" | "turkish" | "türkçe" => "TR",
        "en" | "eng" | "english" | "ingilizce" => "EN-US",
        "de" | "ger" | "german" | "almanca" => "DE",
        "fr" | "fre" | "french" | "fransızca" => "FR",
        "es" | "spa" | "spanish" | "ispanyolca" => "ES",
        "it" | "ita" | "italian" | "italyanca" => "IT",
        other => {
            if other.len() >= 2 && other.len() <= 5 {
                // Use uppercase ISO code if caller supplied one (e.g. "tr", "en-gb")
                return Err(format!("DeepL için desteklenmeyen dil kodu: {other}"));
            }
            "TR"
        }
    };
    let payload = serde_json::json!({
        "text": texts,
        "target_lang": norm_lang,
    });
    let body_bytes = serde_json::to_vec(&payload).map_err(|e| e.to_string())?;
    let auth_header = format!("DeepL-Auth-Key {trimmed_key}");
    let headers = [
        ("Content-Type", "application/json; charset=UTF-8"),
        ("Authorization", auth_header.as_str()),
    ];
    let resp = https_post(
        &url,
        &[host],
        &headers,
        &body_bytes,
        15_000,
        2 * 1024 * 1024,
    )?;
    if matches!(resp.status, 401 | 403) {
        return Err("DeepL API anahtarı geçersiz veya yetkisiz.".to_owned());
    }
    if resp.status == 456 {
        return Err("DeepL aylık karakter kotası doldu.".to_owned());
    }
    if resp.status != 200 {
        return Err(format!("DeepL HTTP {} döndürdü.", resp.status));
    }
    let parsed: serde_json::Value = serde_json::from_slice(&resp.body)
        .map_err(|_| "DeepL yanıtı çözümlenemedi.".to_owned())?;
    let arr = parsed["translations"]
        .as_array()
        .ok_or_else(|| "DeepL çeviri dizisi geçersiz.".to_owned())?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let tr = item["text"]
            .as_str()
            .ok_or_else(|| "DeepL çeviri metni eksik.".to_owned())?;
        out.push(tr.to_owned());
    }
    Ok(out)
}

fn translate_via_microsoft(
    api_key: &str,
    region: Option<&str>,
    texts: &[String],
    target_lang: &str,
) -> Result<Vec<String>, String> {
    let to = url_encode_component(if target_lang.trim().is_empty() { "tr" } else { target_lang.trim() });
    let url = format!("https://api.cognitive.microsofttranslator.com/translate?api-version=3.0&to={to}");
    let body_items: Vec<serde_json::Value> = texts
        .iter()
        .map(|t| serde_json::json!({ "Text": t }))
        .collect();
    let body_bytes = serde_json::to_vec(&body_items).map_err(|e| e.to_string())?;
    let mut headers = vec![
        ("Content-Type", "application/json; charset=UTF-8"),
        ("Ocp-Apim-Subscription-Key", api_key),
    ];
    if let Some(reg) = region {
        headers.push(("Ocp-Apim-Subscription-Region", reg));
    }
    let resp = https_post(
        &url,
        &["api.cognitive.microsofttranslator.com"],
        &headers,
        &body_bytes,
        15_000,
        2 * 1024 * 1024,
    )?;
    if matches!(resp.status, 401 | 403) {
        return Err("Microsoft Translator anahtarı veya bölge bilgisi geçersiz.".to_owned());
    }
    if resp.status != 200 {
        return Err(format!("Microsoft Translator HTTP {} döndürdü.", resp.status));
    }
    let parsed: serde_json::Value = serde_json::from_slice(&resp.body)
        .map_err(|_| "Microsoft Translator yanıtı çözümlenemedi.".to_owned())?;
    let arr = parsed
        .as_array()
        .ok_or_else(|| "Microsoft Translator yanıt dizisi geçersiz.".to_owned())?;
    let mut out = Vec::with_capacity(arr.len());
    for item in arr {
        let tr = item["translations"]
            .as_array()
            .and_then(|t| t.first())
            .and_then(|t| t["text"].as_str())
            .ok_or_else(|| "Microsoft Translator çeviri metni eksik.".to_owned())?;
        out.push(tr.to_owned());
    }
    Ok(out)
}

fn discover_gemini_models(api_key: &str) -> Vec<String> {
    let fallback = vec![
        "gemini-flash-latest".to_owned(),
        "gemini-3.5-flash-lite".to_owned(),
        "gemini-2.5-flash-lite".to_owned(),
        "gemini-2.5-flash".to_owned(),
    ];
    let headers = [("x-goog-api-key", api_key)];
    let Ok(resp) = https_get(
        "https://generativelanguage.googleapis.com/v1beta/models?pageSize=100",
        &["generativelanguage.googleapis.com"],
        &headers,
        10_000,
        1024 * 1024,
    ) else {
        return fallback;
    };
    if resp.status != 200 {
        return fallback;
    }
    let Ok(parsed) = serde_json::from_slice::<serde_json::Value>(&resp.body) else {
        return fallback;
    };
    let Some(items) = parsed["models"].as_array() else {
        return fallback;
    };
    let mut ranked: Vec<(i32, String)> = Vec::new();
    for item in items {
        let Some(full_name) = item["name"].as_str() else {
            continue;
        };
        let model = full_name.strip_prefix("models/").unwrap_or(full_name);
        let lower = model.to_ascii_lowercase();
        if !lower.starts_with("gemini-") {
            continue;
        }
        // Skip deprecated 1.x / 2.0 and non-text models (image, tts, audio, embedding, robotics, live).
        if lower.starts_with("gemini-1.")
            || lower.starts_with("gemini-2.0")
            || lower.contains("embedding")
            || lower.contains("tts")
            || lower.contains("image")
            || lower.contains("audio")
            || lower.contains("live")
            || lower.contains("robotics")
            || lower.contains("computer-use")
            || lower.contains("deep-research")
        {
            continue;
        }
        let supports_gen = item["supportedGenerationMethods"]
            .as_array()
            .is_some_and(|arr| arr.iter().any(|m| m.as_str() == Some("generateContent")));
        if !supports_gen {
            continue;
        }
        let score = if lower.contains("flash-lite") && !lower.contains("preview") {
            100
        } else if lower.contains("flash") && !lower.contains("preview") && lower != "gemini-flash-latest" {
            92
        } else if lower == "gemini-flash-lite-latest" {
            90
        } else if lower == "gemini-flash-latest" {
            85
        } else if lower.contains("flash-lite") {
            80
        } else if lower.contains("flash") {
            75
        } else if !lower.contains("preview") {
            60
        } else {
            40
        };
        ranked.push((score, model.to_owned()));
    }
    if ranked.is_empty() {
        return fallback;
    }
    ranked.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| b.1.cmp(&a.1)));
    ranked.into_iter().take(6).map(|(_, m)| m).collect()
}

fn get_cached_gemini_models(api_key: &str) -> Vec<String> {
    let lock = GEMINI_MODEL_CACHE.get_or_init(|| Mutex::new(Vec::new()));
    if let Ok(guard) = lock.lock()
        && !guard.is_empty()
    {
        return guard.clone();
    }
    let discovered = discover_gemini_models(api_key);
    if let Ok(mut guard) = lock.lock() {
        *guard = discovered.clone();
    }
    discovered
}

fn promote_gemini_model(model: &str) {
    let lock = GEMINI_MODEL_CACHE.get_or_init(|| Mutex::new(Vec::new()));
    if let Ok(mut guard) = lock.lock() {
        guard.retain(|m| m != model);
        guard.insert(0, model.to_owned());
    }
}

fn translate_via_gemini(
    api_key: &str,
    texts: &[String],
    target_lang: &str,
) -> Result<Vec<String>, String> {
    let models = get_cached_gemini_models(api_key);
    let lang_lower = target_lang.trim().to_ascii_lowercase();
    let lang = match lang_lower.as_str() {
        "" | "tr" | "tur" | "turkish" => "Turkish",
        "en" | "eng" | "english" => "English",
        "de" | "ger" | "deu" | "german" => "German",
        "fr" | "fre" | "fra" | "french" => "French",
        "es" | "spa" | "spanish" => "Spanish",
        "it" | "ita" | "italian" => "Italian",
        other => other,
    };
    let prompt = format!(
        "Translate the following JSON array of subtitle strings into {lang}. \
         Preserve line breaks (\\n) and any subtitle tags (<i>, </i>, <b>, {{\"\\an8\"}}, etc.). \
         Return ONLY a valid JSON array of strings with the exact same length ({}).\n\n{}",
        texts.len(),
        serde_json::to_string(texts).map_err(|e| e.to_string())?
    );
    let headers = [
        ("Content-Type", "application/json; charset=UTF-8"),
        ("x-goog-api-key", api_key),
    ];

    let mut last_status = 0u16;
    let mut last_detail = String::new();
    let mut last_transport_err = String::new();
    let mut ok_body: Option<Vec<u8>> = None;
    for model in &models {
        let mut gen_cfg = serde_json::json!({
            "responseMimeType": "application/json",
            "temperature": 0,
        });
        if model.starts_with("gemini-2.5-") || model == "gemini-flash-latest" {
            gen_cfg["thinkingConfig"] = serde_json::json!({ "thinkingBudget": 0 });
        }
        let payload = serde_json::json!({
            "contents": [{ "parts": [{ "text": prompt }] }],
            "generationConfig": gen_cfg,
        });
        let body_bytes = serde_json::to_vec(&payload).map_err(|e| e.to_string())?;
        let url = format!(
            "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        );
        let resp = match https_post(
            &url,
            &["generativelanguage.googleapis.com"],
            &headers,
            &body_bytes,
            35_000,
            2 * 1024 * 1024,
        ) {
            Ok(r) => r,
            Err(e) => {
                last_transport_err = e;
                continue;
            }
        };
        if resp.status == 200 {
            promote_gemini_model(model);
            ok_body = Some(resp.body);
            break;
        }
        last_status = resp.status;
        if let Ok(err_json) = serde_json::from_slice::<serde_json::Value>(&resp.body)
            && let Some(msg) = err_json["error"]["message"].as_str()
        {
            last_detail = msg.to_owned();
        }
        if matches!(resp.status, 401 | 403) {
            return Err(if last_detail.is_empty() {
                "Gemini API anahtarı geçersiz veya yetkisiz.".to_owned()
            } else {
                format!("Gemini API yetki hatası: {last_detail}")
            });
        }
        let detail_lower = last_detail.to_ascii_lowercase();
        if resp.status == 400
            && !detail_lower.contains("model")
            && !detail_lower.contains("thinking")
        {
            return Err(if last_detail.is_empty() {
                "Gemini API isteği reddetti (HTTP 400).".to_owned()
            } else {
                format!("Gemini API HTTP 400: {last_detail}")
            });
        }
    }
    let body = ok_body.ok_or_else(|| {
        if last_status == 0 && !last_transport_err.is_empty() {
            return format!("Gemini bağlantı hatası: {last_transport_err}");
        }
        match last_status {
            503 => "Gemini sunucuları şu an yoğun, lütfen biraz sonra tekrar deneyin veya DeepL / Microsoft Translator kullanın.".to_owned(),
            429 => "Gemini günlük/dakikalık istek kotası doldu. Biraz bekleyin veya DeepL / Microsoft Translator kullanın.".to_owned(),
            500 | 502 | 504 => "Gemini sunucusunda geçici bir hata oluştu, lütfen tekrar deneyin.".to_owned(),
            _ if last_detail.is_empty() => format!("Gemini API HTTP {last_status} döndürdü (uygun model bulunamadı)."),
            _ => format!("Gemini API HTTP {last_status}: {last_detail}"),
        }
    })?;
    let parsed: serde_json::Value = serde_json::from_slice(&body)
        .map_err(|_| "Gemini yanıtı çözümlenemedi.".to_owned())?;
    let raw_text = parsed["candidates"]
        .as_array()
        .and_then(|c| c.first())
        .and_then(|c| c["content"]["parts"].as_array())
        .and_then(|parts| {
            parts
                .iter()
                .filter(|p| !p["thought"].as_bool().unwrap_or(false))
                .find_map(|p| p["text"].as_str())
        })
        .ok_or_else(|| "Gemini çeviri çıktısı boş döndü.".to_owned())?;
    let mut cleaned = raw_text.trim();
    if let Some(rest) = cleaned.strip_prefix("```json") {
        cleaned = rest.trim();
    } else if let Some(rest) = cleaned.strip_prefix("```") {
        cleaned = rest.trim();
    }
    if let Some(rest) = cleaned.strip_suffix("```") {
        cleaned = rest.trim();
    }
    if let (Some(start), Some(end)) = (cleaned.find('['), cleaned.rfind(']'))
        && start < end
    {
        cleaned = &cleaned[start..=end];
    }
    let arr: Vec<String> = serde_json::from_str(cleaned)
        .map_err(|_| "Gemini JSON dizisi çözümlenemedi.".to_owned())?;
    Ok(arr)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn session_credentials_stay_in_memory_and_clear_completely() {
        let state = TranslationSessionState::default();
        assert!(!state.status().unwrap().active);
        assert!(state.set_session_key(TranslationProvider::Gemini, "short", None).is_err());

        let active = state
            .set_session_key(
                TranslationProvider::MicrosoftTranslator,
                "valid-test-api-key-12345",
                Some("westeurope"),
            )
            .unwrap();
        assert!(active.active);
        assert_eq!(active.provider, Some(TranslationProvider::MicrosoftTranslator));
        assert!(active.has_region);
        // Ensure serialization of status never leaks the key
        let json = serde_json::to_string(&active).unwrap();
        assert!(!json.contains("valid-test-api-key-12345"));

        let cleared = state.clear().unwrap();
        assert!(!cleared.active);
        assert_eq!(cleared.provider, None);
    }
}
