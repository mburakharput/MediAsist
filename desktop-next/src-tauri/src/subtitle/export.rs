/// Non-overwriting subtitle exports in SRT, WebVTT and ASS formats.
/// Mirrors `AltyaziDisAktar.py` and `AssDisAktarim.py`.
use super::{
    encoding::{SrtEncoding, encode_with_encoding},
    model::{Cue, MAX_TIME_MS, exclusive_write_fsync, format_stamp, srt_bytes_utf8_bom, validate_cues},
};
use regex::Regex;
use std::{
    collections::{HashMap, HashSet},
    fs,
    path::{Path, PathBuf},
};

#[derive(Clone, Debug, Default, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct AssExportOptions {
    pub width: Option<i64>,
    pub height: Option<i64>,
    pub font: Option<String>,
    pub size: Option<f64>,
    pub outline: Option<f64>,
    pub shadow: Option<f64>,
    pub rotation: Option<f64>,
    pub fade_in: Option<i64>,
    pub fade_out: Option<i64>,
    pub alignment: Option<i64>,
    pub color: Option<String>,
    pub border_color: Option<String>,
    pub placement: Option<String>,
    pub x: Option<i64>,
    pub y: Option<i64>,
    pub x2: Option<i64>,
    pub y2: Option<i64>,
}

pub fn ass_color(value: &str) -> Result<String, String> {
    let re = Regex::new(r"^#[0-9a-fA-F]{6}$").expect("valid static regex");
    if !re.is_match(value) {
        return Err("Renk #RRGGBB biçiminde olmalı.".to_owned());
    }
    Ok(format!("&H{}{}{}&", &value[5..7], &value[3..5], &value[1..3]))
}

pub fn ass_timestamp(milliseconds: i64) -> Result<String, String> {
    if !(0..360_000_000).contains(&milliseconds) {
        return Err("Geçersiz altyazı zamanı.".to_owned());
    }
    let cs = milliseconds / 10;
    Ok(format!(
        "{}:{:02}:{:02}.{:02}",
        cs / 360_000,
        (cs / 6_000) % 60,
        (cs / 100) % 60,
        cs % 100
    ))
}

fn decode_basic_html_entities(s: &str) -> String {
    s.replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", "\"")
        .replace("&#39;", "'")
        .replace("&apos;", "'")
        .replace("&amp;", "&")
}

fn parse_font_attrs(attr_str: &str) -> HashMap<String, String> {
    let attr_re = Regex::new(
        r#"([A-Za-z_][A-Za-z0-9_.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+))"#,
    )
    .expect("valid static regex");
    let mut map = HashMap::new();
    for caps in attr_re.captures_iter(attr_str) {
        let key = caps[1].to_ascii_lowercase();
        let val = caps
            .get(2)
            .or_else(|| caps.get(3))
            .or_else(|| caps.get(4))
            .map(|m| decode_basic_html_entities(m.as_str()))
            .unwrap_or_default();
        map.insert(key, val);
    }
    map
}

/// Convert SRT cue text with safe HTML subset + optional `{\an1..9}` into ASS dialogue text.
/// Mirrors `AssDisAktarim.py::ass_text()`.
pub fn ass_text(text: &str) -> Result<String, String> {
    let pos_re = Regex::new(r"\{\\an[1-9]\}").expect("valid static regex");
    let first_pos = pos_re.find(text).map(|m| m.as_str().to_owned());
    let without_pos = pos_re.replace_all(text, "");

    let tag_re = Regex::new(r"<\s*(/?)\s*([A-Za-z0-9]+)([^>]*)>").expect("valid static regex");
    let mut output = String::new();
    let mut stack: Vec<(String, String)> = Vec::new();
    let mut fonts: Vec<HashMap<String, String>> = Vec::new();

    let push_plain = |plain: &str, out: &mut String| -> Result<(), String> {
        let decoded = decode_basic_html_entities(plain);
        if decoded.chars().any(|c| matches!(c, '{' | '}' | '\\')) {
            return Err(
                "ASS aktarımında düz metindeki süslü parantez ve ters eğik çizgileri önce kontrol edin."
                    .to_owned(),
            );
        }
        let norm = decoded
            .replace("\r\n", "\n")
            .replace('\r', "\n")
            .replace('\n', r"\N");
        out.push_str(&norm);
        Ok(())
    };

    let mut cursor = 0usize;
    for caps in tag_re.captures_iter(&without_pos) {
        let full = caps.get(0).unwrap();
        push_plain(&without_pos[cursor..full.start()], &mut output)?;
        cursor = full.end();

        let is_closing = &caps[1] == "/";
        let tag_name = caps[2].to_ascii_lowercase();
        let attr_part = &caps[3];

        if !is_closing {
            if tag_name == "br" {
                output.push_str(r"\N");
                continue;
            }
            if matches!(tag_name.as_str(), "i" | "b" | "u" | "s") {
                output.push_str(&format!("{{\\{tag_name}1}}"));
                stack.push((tag_name.clone(), format!("{{\\{tag_name}0}}")));
                continue;
            }
            if tag_name != "font" {
                return Err(format!(
                    "ASS aktarımında desteklenmeyen metin etiketi: {tag_name}"
                ));
            }
            let attrs = parse_font_attrs(attr_part);
            let previous = fonts.last().cloned().unwrap_or_default();
            let mut current = previous.clone();
            let mut opening = Vec::new();
            let mut closing = Vec::new();

            for (key, code) in [("color", "c"), ("face", "fn"), ("size", "fs")] {
                let Some(raw_val) = attrs.get(key) else {
                    continue;
                };
                let val = if key == "color" {
                    ass_color(raw_val)?
                } else if key == "size" {
                    let parsed: i32 = raw_val
                        .parse()
                        .map_err(|_| "Metindeki yazı boyutu geçersiz.".to_owned())?;
                    if !raw_val.bytes().all(|b| b.is_ascii_digit()) || !(8..=300).contains(&parsed)
                    {
                        return Err("Metindeki yazı boyutu geçersiz.".to_owned());
                    }
                    raw_val.clone()
                } else {
                    if raw_val.is_empty()
                        || raw_val
                            .chars()
                            .any(|c| matches!(c, ',' | '\r' | '\n' | '{' | '}' | '\\'))
                    {
                        return Err("Metindeki yazı tipi geçersiz.".to_owned());
                    }
                    raw_val.clone()
                };
                opening.push(format!("\\{code}{val}"));
                let prev_val = previous.get(key).map(String::as_str).unwrap_or("");
                closing.push(format!("\\{code}{prev_val}"));
                current.insert(key.to_owned(), val);
            }
            if !opening.is_empty() {
                output.push_str(&format!("{{{}}}", opening.join("")));
            }
            let close_tag = if closing.is_empty() {
                String::new()
            } else {
                format!("{{{}}}", closing.join(""))
            };
            fonts.push(current);
            stack.push(("font".to_owned(), close_tag));
        } else {
            if tag_name == "br" {
                continue;
            }
            let Some((top_tag, close_str)) = stack.pop() else {
                return Err("Altyazıda iç içe biçim etiketleri eşleşmiyor.".to_owned());
            };
            if top_tag != tag_name {
                return Err("Altyazıda iç içe biçim etiketleri eşleşmiyor.".to_owned());
            }
            output.push_str(&close_str);
            if tag_name == "font" {
                fonts.pop();
            }
        }
    }
    push_plain(&without_pos[cursor..], &mut output)?;

    // Reject stray '<' or '>' that were not well-formed tags
    if without_pos[cursor..].contains('<') {
        return Err("Altyazıda kapatılmamış biçim etiketi var.".to_owned());
    }
    if !stack.is_empty() {
        return Err("Altyazıda kapatılmamış biçim etiketi var.".to_owned());
    }

    Ok(format!("{}{output}", first_pos.unwrap_or_default()))
}

fn format_num_py(v: f64) -> String {
    if v.fract() == 0.0 {
        format!("{}", v as i64)
    } else {
        format!("{v}")
    }
}

/// Render cues to ASS v4.00+ script text. Mirrors `AssDisAktarim.py::render_ass()`.
pub fn render_ass(
    cues: &[Cue],
    options: Option<&AssExportOptions>,
    indices: Option<&[usize]>,
) -> Result<String, String> {
    if cues.is_empty() {
        return Err("Önce altyazı ekleyin.".to_owned());
    }
    let opts = options.cloned().unwrap_or_default();
    let check_int = |v: i64, min: i64, max: i64, key: &str| -> Result<i64, String> {
        if !(min..=max).contains(&v) {
            Err(format!("Geçersiz ASS ayarı: {key}"))
        } else {
            Ok(v)
        }
    };
    let check_float = |v: f64, min: f64, max: f64, key: &str| -> Result<f64, String> {
        if !v.is_finite() || v < min || v > max {
            Err(format!("Geçersiz ASS ayarı: {key}"))
        } else {
            Ok(v)
        }
    };

    let width = check_int(opts.width.unwrap_or(1920), 1, 16384, "width")?;
    let height = check_int(opts.height.unwrap_or(1080), 1, 16384, "height")?;
    let size = check_float(opts.size.unwrap_or(48.0), 8.0, 300.0, "size")?;
    let outline = check_float(opts.outline.unwrap_or(2.0), 0.0, 20.0, "outline")?;
    let shadow = check_float(opts.shadow.unwrap_or(1.0), 0.0, 20.0, "shadow")?;
    let rotation = check_float(opts.rotation.unwrap_or(0.0), -360.0, 360.0, "rotation")?;
    let fade_in = check_int(opts.fade_in.unwrap_or(0), 0, 60000, "fade_in")?;
    let fade_out = check_int(opts.fade_out.unwrap_or(0), 0, 60000, "fade_out")?;
    let alignment = check_int(opts.alignment.unwrap_or(0), 0, 9, "alignment")?;

    let font = opts.font.unwrap_or_else(|| "Arial".to_owned());
    if font.trim().is_empty()
        || font
            .chars()
            .any(|c| matches!(c, ',' | '\r' | '\n' | '{' | '}' | '\\'))
    {
        return Err("Yazı tipi adı geçersiz.".to_owned());
    }
    let primary = ass_color(opts.color.as_deref().unwrap_or("#ffffff"))?;
    let border = ass_color(opts.border_color.as_deref().unwrap_or("#000000"))?;
    let placement = opts.placement.unwrap_or_else(|| "normal".to_owned());
    if !matches!(placement.as_str(), "normal" | "fixed" | "move") {
        return Err("Konum türü geçersiz.".to_owned());
    }
    let x = check_int(opts.x.unwrap_or(0), 0, width, "x")?;
    let y = check_int(opts.y.unwrap_or(0), 0, height, "y")?;
    let x2 = check_int(opts.x2.unwrap_or(0), 0, width, "x2")?;
    let y2 = check_int(opts.y2.unwrap_or(0), 0, height, "y2")?;

    let selected: HashSet<usize> = match indices {
        Some(ix) => {
            for &i in ix {
                if i >= cues.len() {
                    return Err("Satır seçimi geçersiz.".to_owned());
                }
            }
            ix.iter().copied().collect()
        }
        None => (0..cues.len()).collect(),
    };

    let pos_re = Regex::new(r"\{\\an[1-9]\}").expect("valid static regex");
    let header = format!(
        "[Script Info]\n\
ScriptType: v4.00+\n\
PlayResX: {width}\n\
PlayResY: {height}\n\
WrapStyle: 0\n\
ScaledBorderAndShadow: yes\n\n\
[V4+ Styles]\n\
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n\
Style: Default,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,1,2,30,30,30,1\n\n\
[Events]\n\
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    );

    let mut lines = Vec::with_capacity(cues.len());
    for (i, cue) in cues.iter().enumerate() {
        if cue.end > MAX_TIME_MS {
            return Err("Geçersiz altyazı zamanı.".to_owned());
        }
        let start = ass_timestamp(cue.start)?;
        let end = ass_timestamp(cue.end)?;
        if cue.end - cue.start < 10 || cue.text.trim().is_empty() {
            return Err("ASS satırı boş veya süresi çok kısa.".to_owned());
        }
        let mut text = ass_text(&cue.text)?;
        if selected.contains(&i) {
            if fade_in + fade_out > cue.end - cue.start {
                return Err("Görünme/kaybolma süresi satır süresini aşıyor.".to_owned());
            }
            let mut tags = format!(
                "\\fn{font}\\fs{}\\c{primary}\\3c{border}\\bord{}\\shad{}\\frz{}",
                format_num_py(size),
                format_num_py(outline),
                format_num_py(shadow),
                format_num_py(rotation),
            );
            if alignment != 0 {
                text = pos_re.replace_all(&text, "").into_owned();
                tags.push_str(&format!("\\an{alignment}"));
            }
            if placement == "fixed" {
                tags.push_str(&format!("\\pos({x},{y})"));
            } else if placement == "move" {
                tags.push_str(&format!("\\move({x},{y},{x2},{y2})"));
            }
            if fade_in != 0 || fade_out != 0 {
                tags.push_str(&format!("\\fad({fade_in},{fade_out})"));
            }
            text = format!("{{{tags}}}{text}");
        }
        lines.push(format!("Dialogue: 0,{start},{end},Default,,0,0,0,,{text}"));
    }

    Ok(format!("{header}{}\n", lines.join("\n")))
}

fn strip_tags_plain(text: &str) -> String {
    let ass_re = Regex::new(r"\{\\[^}]*\}").expect("valid static regex");
    let html_re = Regex::new(r"(?i)</?(?:i|b|u|font|s)\b[^>]*>").expect("valid static regex");
    let t1 = ass_re.replace_all(text, "");
    html_re.replace_all(&t1, "").into_owned()
}

fn format_sbv_stamp(ms: i64) -> String {
    let clamped = ms.max(0);
    let h = clamped / 3_600_000;
    let m = (clamped % 3_600_000) / 60_000;
    let s = (clamped % 60_000) / 1_000;
    let rem = clamped % 1_000;
    format!("{h}:{m:02}:{s:02}.{rem:03}")
}

fn format_lrc_stamp(ms: i64) -> String {
    let clamped = ms.max(0);
    let total_m = clamped / 60_000;
    let s = (clamped % 60_000) / 1_000;
    let cs = (clamped % 1_000) / 10;
    format!("[{total_m:02}:{s:02}.{cs:02}]")
}

fn escape_xml(input: &str) -> String {
    input
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&apos;")
}

/// Render cues to `.srt`, `.vtt`, `.ass`, `.ssa`, `.sub`, `.sbv`, `.lrc`, `.ttml`, or `.txt` bytes.
pub fn render_export_bytes(
    cues: &[Cue],
    suffix: &str,
    options: Option<&AssExportOptions>,
    indices: Option<&[usize]>,
) -> Result<Vec<u8>, String> {
    validate_cues(cues)?;
    let lower = suffix.trim().to_ascii_lowercase();
    match lower.as_str() {
        ".srt" | "srt" => srt_bytes_utf8_bom(cues),
        ".ass" | "ass" => {
            let ass = render_ass(cues, options, indices)?;
            encode_with_encoding(&ass, SrtEncoding::Utf8Bom)
        }
        ".ssa" | "ssa" => {
            let ass = render_ass(cues, options, indices)?;
            let ssa = ass
                .replace("ScriptType: v4.00+", "ScriptType: v4.00")
                .replace("[V4+ Styles]", "[V4 Styles]");
            encode_with_encoding(&ssa, SrtEncoding::Utf8Bom)
        }
        ".vtt" | "vtt" => {
            let ass_tag_re = Regex::new(r"\{\\[^}]*\}").expect("valid static regex");
            let font_tag_re = Regex::new(r"(?i)</?font\b[^>]*>").expect("valid static regex");
            let blocks: Vec<String> = cues
                .iter()
                .enumerate()
                .map(|(i, cue)| {
                    let t1 = ass_tag_re.replace_all(&cue.text, "");
                    let t2 = font_tag_re.replace_all(&t1, "");
                    format!(
                        "{}\n{} --> {}\n{}",
                        i + 1,
                        format_stamp(cue.start).replace(',', "."),
                        format_stamp(cue.end).replace(',', "."),
                        t2
                    )
                })
                .collect();
            Ok(format!("WEBVTT\n\n{}\n", blocks.join("\n\n")).into_bytes())
        }
        ".sub" | "sub" => {
            // MicroDVD frame-based format (23.976 fps default)
            let fps = 23.976_f64;
            let lines: Vec<String> = cues
                .iter()
                .map(|cue| {
                    let start_f = ((cue.start.max(0) as f64) * fps / 1000.0).round() as i64;
                    let end_f = ((cue.end.max(0) as f64) * fps / 1000.0).round() as i64;
                    let text = strip_tags_plain(&cue.text).replace("\r\n", "|").replace('\n', "|");
                    format!("{{{start_f}}}{{{end_f}}}{text}")
                })
                .collect();
            encode_with_encoding(&format!("{}\n", lines.join("\n")), SrtEncoding::Utf8Bom)
        }
        ".sbv" | "sbv" => {
            let blocks: Vec<String> = cues
                .iter()
                .map(|cue| {
                    let text = strip_tags_plain(&cue.text);
                    format!(
                        "{},{}\n{}",
                        format_sbv_stamp(cue.start),
                        format_sbv_stamp(cue.end),
                        text
                    )
                })
                .collect();
            Ok(format!("{}\n", blocks.join("\n\n")).into_bytes())
        }
        ".lrc" | "lrc" => {
            let lines: Vec<String> = cues
                .iter()
                .map(|cue| {
                    let text = strip_tags_plain(&cue.text).replace("\r\n", " ").replace('\n', " ");
                    format!("{}{}", format_lrc_stamp(cue.start), text.trim())
                })
                .collect();
            Ok(format!("{}\n", lines.join("\n")).into_bytes())
        }
        ".ttml" | "ttml" | ".dfxp" | "dfxp" => {
            let mut body = String::from(
                "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<tt xmlns=\"http://www.w3.org/ns/ttml\" xml:lang=\"tr\">\n  <body>\n    <div>\n",
            );
            for cue in cues {
                let b = format_stamp(cue.start).replace(',', ".");
                let e = format_stamp(cue.end).replace(',', ".");
                let text = escape_xml(&strip_tags_plain(&cue.text))
                    .replace("\r\n", "<br/>")
                    .replace('\n', "<br/>");
                body.push_str(&format!("      <p begin=\"{b}\" end=\"{e}\">{text}</p>\n"));
            }
            body.push_str("    </div>\n  </body>\n</tt>\n");
            Ok(body.into_bytes())
        }
        ".txt" | "txt" => {
            let blocks: Vec<String> = cues
                .iter()
                .map(|cue| strip_tags_plain(&cue.text))
                .collect();
            encode_with_encoding(&format!("{}\n", blocks.join("\n\n")), SrtEncoding::Utf8Bom)
        }
        _ => Err("Desteklenmeyen dışa aktarma biçimi.".to_owned()),
    }
}

/// Export cues to a distinct non-existing file without touching `source`.
/// Mirrors `AltyaziDisAktar.py::export_copy()`.
pub fn export_subtitle_copy(
    source: &Path,
    target: &Path,
    cues: &[Cue],
    options: Option<&AssExportOptions>,
    indices: Option<&[usize]>,
) -> Result<PathBuf, String> {
    let src_canon = fs::canonicalize(source).unwrap_or_else(|_| source.to_path_buf());
    let tgt_canon = fs::canonicalize(target).unwrap_or_else(|_| target.to_path_buf());
    if src_canon.to_string_lossy().to_lowercase() == tgt_canon.to_string_lossy().to_lowercase() {
        return Err("Kaynak dosyanın üzerine dışa aktarılmaz. Farklı bir ad seçin.".to_owned());
    }
    let suffix = target
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| format!(".{}", e.to_ascii_lowercase()))
        .ok_or_else(|| "Desteklenmeyen dışa aktarma biçimi.".to_owned())?;
    let payload = render_export_bytes(cues, &suffix, options, indices)?;
    exclusive_write_fsync(target, &payload).map_err(|e| {
        if e.kind() == std::io::ErrorKind::AlreadyExists {
            "Hedef dosya zaten mevcut; üzerine yazılmadı.".to_owned()
        } else {
            format!("Dışa aktarma başarısız: {e}")
        }
    })?;
    Ok(target.to_path_buf())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn renders_vtt_and_ass_preserving_styles_and_rejecting_unsafe_markup() {
        let cues = vec![
            Cue {
                start: 1250,
                end: 3500,
                text: r##"{\an8}<i>Merhaba</i> <font color="#ff00aa" size="36">Dünya</font>"##
                    .into(),
            },
            Cue {
                start: 4000,
                end: 6000,
                text: "İkinci\nsatır".into(),
            },
        ];

        // VTT strips {\an8} and <font> while keeping <i>
        let vtt = String::from_utf8(render_export_bytes(&cues, ".vtt", None, None).unwrap()).unwrap();
        assert!(vtt.starts_with("WEBVTT\n\n1\n00:00:01.250 --> 00:00:03.500\n<i>Merhaba</i> Dünya\n"));

        // ASS converts #ff00aa -> &Haa00ff&, preserves {\an8}, converts \n -> \N, includes BOM
        let ass_bytes = render_export_bytes(&cues, ".ass", None, None).unwrap();
        assert!(ass_bytes.starts_with(b"\xef\xbb\xbf"));
        let ass_str = std::str::from_utf8(&ass_bytes[3..]).unwrap();
        assert!(ass_str.contains(r"{\an8}{\i1}Merhaba{\i0} {\c&Haa00ff&\fs36}Dünya{\c\fs}"));
        assert!(ass_str.contains(r"İkinci\Nsatır"));

        // Plain-text curly braces rejected in ASS export
        let unsafe_cue = vec![Cue {
            start: 1000,
            end: 2000,
            text: "Süslü {parantez}".into(),
        }];
        assert!(render_ass(&unsafe_cue, None, None).is_err());
    }
}
