use super::AppError;
use serde::Deserialize;
use serde_json::{Map, Value};

fn version_one<'de, D: serde::Deserializer<'de>>(deserializer: D) -> Result<(), D::Error> {
    match u32::deserialize(deserializer)? {
        1 => Ok(()),
        _ => Err(serde::de::Error::custom("unsupported protocol version")),
    }
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
#[allow(clippy::manual_non_exhaustive)]
pub struct Request {
    #[serde(rename = "schemaVersion", deserialize_with = "version_one")]
    _schema_version: (),
    pub request_id: String,
    pub operation: String,
    pub payload: Map<String, Value>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Response {
    #[serde(rename = "schemaVersion", deserialize_with = "version_one")]
    _schema_version: (),
    request_id: String,
    ok: bool,
    result: Value,
    #[serde(deserialize_with = "Option::deserialize")]
    error: Option<AppError>,
}

fn json_line(line: &[u8], max_bytes: usize) -> Result<&[u8], &'static str> {
    if line.len() > max_bytes {
        return Err("protocol line exceeds limit");
    }
    let body = line.strip_suffix(b"\n").ok_or("missing line terminator")?;
    let body = body.strip_suffix(b"\r").unwrap_or(body);
    if body.contains(&b'\n') || body.contains(&b'\r') {
        return Err("expected exactly one protocol line");
    }
    if body.iter().find(|&&byte| byte != b' ' && byte != b'\t') != Some(&b'{') {
        return Err("expected protocol object");
    }
    Ok(body)
}

pub fn parse_request(line: &[u8], max_bytes: usize) -> Result<Request, &'static str> {
    let request: Request =
        serde_json::from_slice(json_line(line, max_bytes)?).map_err(|_| "invalid request")?;
    if request.request_id.is_empty() || request.operation.is_empty() {
        return Err("missing request identity");
    }
    Ok(request)
}

pub fn parse_response(
    line: &[u8],
    max_bytes: usize,
    request_id: &str,
) -> Result<Result<Value, AppError>, &'static str> {
    let response: Response =
        serde_json::from_slice(json_line(line, max_bytes)?).map_err(|_| "invalid response")?;
    if request_id.is_empty() || response.request_id != request_id {
        return Err("mismatched request identity");
    }
    match (response.ok, response.result, response.error) {
        (true, result, None) if !result.is_null() => Ok(Ok(result)),
        (false, Value::Null, Some(error)) => Ok(Err(error)),
        _ => Err("inconsistent response"),
    }
}

#[cfg(test)]
mod tests {
    use super::{parse_request, parse_response};
    use serde_json::Value;

    #[test]
    fn shared_protocol_cases() {
        let cases: Vec<Value> = serde_json::from_str(include_str!(
            "../../../contracts/v1/compatibility.fixture.json"
        ))
        .unwrap();
        for case in cases {
            let line = case["line"].as_str().unwrap().as_bytes();
            let limit = case["maxBytes"].as_u64().unwrap_or(1024) as usize;
            let valid = match case["requestId"].as_str() {
                Some(id) => parse_response(line, limit, id).is_ok(),
                None => parse_request(line, limit).is_ok(),
            };
            assert_eq!(valid, case["valid"].as_bool().unwrap(), "{}", case["name"]);
        }
    }
}
