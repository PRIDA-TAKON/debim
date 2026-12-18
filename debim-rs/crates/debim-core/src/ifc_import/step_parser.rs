use std::borrow::Cow;
use std::collections::HashMap;
use thiserror::Error;

pub type EntityId = u32;

#[derive(Debug, Error)]
pub enum StepError {
    #[error("Failed to read IFC file: {0}")]
    Io(#[from] std::io::Error),
    #[error("Input appears to be a Git LFS pointer rather than an IFC STEP file")]
    GitLfsPointer,
    #[error("Invalid IFC file: missing ISO-10303-21; header")]
    MissingHeader,
    #[error("Unsupported legacy IFC schema '{0}'. debim supports IFC2X3, IFC4, and IFC4X3.")]
    UnsupportedSchema(String),
    #[error("Malformed STEP content: {0}")]
    Malformed(String),
}

#[derive(Debug, Clone, Copy)]
pub struct StepEntity<'a> {
    pub id: EntityId,
    /// Uppercase IFC type name slice (trimmed), e.g. "IFCWALLSTANDARDCASE"
    pub type_name: &'a str,
    /// Raw argument substring inside outer `(...)`
    pub raw_args: &'a str,
}

#[derive(Debug, Clone, PartialEq)]
pub enum StepValue<'a> {
    Null,
    Derived,
    Ref(EntityId),
    Int(i64),
    Float(f64),
    Str(Cow<'a, str>),
    Enum(&'a str),
    List(Vec<StepValue<'a>>),
    Typed(&'a str, Box<StepValue<'a>>),
}

impl<'a> StepValue<'a> {
    pub fn as_ref(&self) -> Option<EntityId> {
        match self {
            StepValue::Ref(id) => Some(*id),
            _ => None,
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            StepValue::Str(s) => Some(s.as_ref()),
            StepValue::Typed(_, inner) => inner.as_str(),
            _ => None,
        }
    }

    pub fn as_enum(&self) -> Option<&str> {
        match self {
            StepValue::Enum(e) => Some(e),
            _ => None,
        }
    }

    pub fn as_f64(&self) -> Option<f64> {
        match self {
            StepValue::Float(v) => Some(*v),
            StepValue::Int(v) => Some(*v as f64),
            StepValue::Typed(_, inner) => inner.as_f64(),
            _ => None,
        }
    }

    pub fn as_i64(&self) -> Option<i64> {
        match self {
            StepValue::Int(v) => Some(*v),
            StepValue::Typed(_, inner) => inner.as_i64(),
            _ => None,
        }
    }

    pub fn as_list(&self) -> Option<&[StepValue<'a>]> {
        match self {
            StepValue::List(v) => Some(v.as_slice()),
            _ => None,
        }
    }

    pub fn is_null(&self) -> bool {
        matches!(self, StepValue::Null | StepValue::Derived)
    }
}

enum EntityStore<'a> {
    Dense(Vec<Option<StepEntity<'a>>>),
    Sparse(HashMap<EntityId, StepEntity<'a>>),
}

pub struct StepModel<'a> {
    pub schema: String,
    pub length_scale: f64,
    /// Direct O(1) lookup by EntityId (dense Vec for normal IDs, HashMap for large sparse IDs)
    entities: EntityStore<'a>,
    /// Uppercase IFC type name -> list of EntityIds
    by_type: HashMap<String, Vec<EntityId>>,
    pub entity_count: usize,
}

const UNSUPPORTED_SCHEMAS: &[&str] = &["IFC20_LONGFORM", "IFC2X_FINAL", "IFC2X2_FINAL"];

impl<'a> StepModel<'a> {
    /// Parse an ISO-10303-21 STEP buffer with zero-copy entity slicing.
    pub fn parse(input: &'a str) -> Result<Self, StepError> {
        let trimmed_start = input.trim_start_matches('\u{feff}').trim_start();

        // 1. Pre-flight check: Git LFS pointer
        if trimmed_start.len() < 512
            && trimmed_start.starts_with("version https://git-lfs.github.com/spec/v1")
        {
            return Err(StepError::GitLfsPointer);
        }

        // 2. Pre-flight check: ISO-10303-21 header
        let head_end = input.len().min(4096);
        let head = &input[..head_end];
        if !head.contains("ISO-10303-21;") {
            return Err(StepError::MissingHeader);
        }

        // 3. Extract FILE_SCHEMA and reject unsupported legacy schemas
        let schema = extract_file_schema(head).unwrap_or_else(|| "IFC4".to_string());
        let schema_upper = schema.to_uppercase();
        if UNSUPPORTED_SCHEMAS.contains(&schema_upper.as_str()) {
            return Err(StepError::UnsupportedSchema(schema_upper));
        }

        // 4. Find DATA; section
        let data_start = find_data_section(input).unwrap_or(0);
        let bytes = input.as_bytes();
        let len = bytes.len();

        // Single-pass zero-copy entity scanner
        let mut parsed_entities: Vec<StepEntity<'a>> = Vec::with_capacity(len / 64);
        let mut max_id: u32 = 0;

        let mut i = data_start;
        while i < len {
            let b = bytes[i];
            // Skip whitespace
            if b.is_ascii_whitespace() {
                i += 1;
                continue;
            }
            // Skip STEP block comments /* ... */
            if b == b'/' && i + 1 < len && bytes[i + 1] == b'*' {
                i += 2;
                while i + 1 < len && !(bytes[i] == b'*' && bytes[i + 1] == b'/') {
                    i += 1;
                }
                i = (i + 2).min(len);
                continue;
            }
            // Check for ENDSEC;
            if b == b'E' && input[i..].starts_with("ENDSEC;") {
                break;
            }
            // Entity record starts with '#'
            if b == b'#' {
                i += 1;
                let id_start = i;
                while i < len && bytes[i].is_ascii_digit() {
                    i += 1;
                }
                if i == id_start {
                    continue;
                }
                let id: u32 = match input[id_start..i].parse() {
                    Ok(v) => v,
                    Err(_) => continue,
                };

                // Skip whitespace and '='
                while i < len && (bytes[i].is_ascii_whitespace() || bytes[i] == b'=') {
                    i += 1;
                }
                // Skip optional comment between '=' and type name
                if i + 1 < len && bytes[i] == b'/' && bytes[i + 1] == b'*' {
                    i += 2;
                    while i + 1 < len && !(bytes[i] == b'*' && bytes[i + 1] == b'/') {
                        i += 1;
                    }
                    i = (i + 2).min(len);
                    while i < len && bytes[i].is_ascii_whitespace() {
                        i += 1;
                    }
                }

                // Read type name
                let type_start = i;
                while i < len && (bytes[i].is_ascii_alphanumeric() || bytes[i] == b'_') {
                    i += 1;
                }
                let type_name = &input[type_start..i];

                // Advance to opening '('
                while i < len && bytes[i] != b'(' && bytes[i] != b';' {
                    i += 1;
                }
                if i >= len || bytes[i] != b'(' {
                    if i < len && bytes[i] == b';' {
                        i += 1;
                    }
                    continue;
                }
                let args_start = i + 1;
                let mut depth: i32 = 1;
                i += 1;
                let mut in_str = false;
                let mut args_end = args_start;

                while i < len {
                    let c = bytes[i];
                    if in_str {
                        if c == b'\\' {
                            if i + 1 < len && bytes[i + 1] == b'\\' {
                                i += 2;
                                continue;
                            }
                            if i + 3 < len && bytes[i + 1] == b'S' && bytes[i + 2] == b'\\' {
                                i += 4;
                                continue;
                            }
                        }
                        if c == b'\'' {
                            if i + 1 < len && bytes[i + 1] == b'\'' {
                                i += 2;
                                continue;
                            }
                            in_str = false;
                        }
                        i += 1;
                        continue;
                    }
                    match c {
                        b'\'' => {
                            in_str = true;
                            i += 1;
                        }
                        b'/' if i + 1 < len && bytes[i + 1] == b'*' => {
                            i += 2;
                            while i + 1 < len && !(bytes[i] == b'*' && bytes[i + 1] == b'/') {
                                i += 1;
                            }
                            i = (i + 2).min(len);
                        }
                        b'(' => {
                            depth += 1;
                            i += 1;
                        }
                        b')' => {
                            depth -= 1;
                            if depth == 0 {
                                args_end = i;
                                i += 1;
                                break;
                            }
                            i += 1;
                        }
                        _ => {
                            i += 1;
                        }
                    }
                }

                // Advance past ';'
                while i < len && bytes[i] != b';' {
                    if bytes[i] == b'\'' {
                        i += 1;
                        while i < len {
                            if bytes[i] == b'\'' {
                                if i + 1 < len && bytes[i + 1] == b'\'' {
                                    i += 2;
                                    continue;
                                }
                                i += 1;
                                break;
                            }
                            i += 1;
                        }
                    } else {
                        i += 1;
                    }
                }
                if i < len && bytes[i] == b';' {
                    i += 1;
                }

                if !type_name.is_empty() {
                    if id > max_id {
                        max_id = id;
                    }
                    parsed_entities.push(StepEntity {
                        id,
                        type_name,
                        raw_args: &input[args_start..args_end],
                    });
                }
            } else {
                // Skip to next line or ';'
                i += 1;
            }
        }

        let entity_count = parsed_entities.len();
        let mut by_type: HashMap<String, Vec<EntityId>> = HashMap::with_capacity(256);
        let entities = if (max_id as usize) < 50_000_000 {
            let mut dense: Vec<Option<StepEntity<'a>>> = vec![None; (max_id as usize) + 1];
            for ent in parsed_entities {
                dense[ent.id as usize] = Some(ent);
                let key = ent.type_name.to_ascii_uppercase();
                by_type.entry(key).or_default().push(ent.id);
            }
            EntityStore::Dense(dense)
        } else {
            let mut sparse: HashMap<EntityId, StepEntity<'a>> =
                HashMap::with_capacity(entity_count);
            for ent in parsed_entities {
                let key = ent.type_name.to_ascii_uppercase();
                by_type.entry(key).or_default().push(ent.id);
                sparse.insert(ent.id, ent);
            }
            EntityStore::Sparse(sparse)
        };

        let mut model = StepModel {
            schema: schema_upper,
            length_scale: 1.0,
            entities,
            by_type,
            entity_count,
        };
        model.length_scale = detect_length_scale(&model);
        Ok(model)
    }

    #[inline]
    pub fn get(&self, id: EntityId) -> Option<StepEntity<'a>> {
        match &self.entities {
            EntityStore::Dense(v) => v.get(id as usize).copied().flatten(),
            EntityStore::Sparse(m) => m.get(&id).copied(),
        }
    }

    /// Return entity IDs matching an exact uppercase IFC type name (e.g. "IFCWALL").
    pub fn ids_by_exact_type(&self, upper_type: &str) -> &[EntityId] {
        self.by_type
            .get(upper_type)
            .map(|v| v.as_slice())
            .unwrap_or(&[])
    }

    /// Return entity IDs matching any of the given uppercase IFC type names.
    pub fn ids_by_types(&self, upper_types: &[&str]) -> Vec<EntityId> {
        let mut out = Vec::new();
        for t in upper_types {
            if let Some(ids) = self.by_type.get(*t) {
                out.extend_from_slice(ids);
            }
        }
        out
    }

    /// Iterate all registered type names and their entity IDs.
    pub fn iter_types(&self) -> impl Iterator<Item = (&str, &[EntityId])> {
        self.by_type.iter().map(|(k, v)| (k.as_str(), v.as_slice()))
    }

    /// Parse all top-level arguments of an entity into `StepValue`s.
    pub fn parse_args(&self, id: EntityId) -> Vec<StepValue<'a>> {
        match self.get(id) {
            Some(ent) => parse_arg_list(ent.raw_args),
            None => Vec::new(),
        }
    }

    /// Get a single parsed argument at 0-based index `idx` without parsing the entire list.
    pub fn get_arg(&self, id: EntityId, idx: usize) -> Option<StepValue<'a>> {
        let ent = self.get(id)?;
        let raw = nth_top_level_arg(ent.raw_args, idx)?;
        Some(parse_value(raw))
    }

    /// Helper: get entity's `GlobalId` (attribute 0 on IfcRoot).
    pub fn global_id(&self, id: EntityId) -> Option<String> {
        self.get_arg(id, 0)
            .and_then(|v| v.as_str().map(|s| s.to_string()))
    }

    /// Helper: get entity's `Name` (attribute 2 on IfcRoot).
    pub fn name(&self, id: EntityId) -> Option<String> {
        self.get_arg(id, 2)
            .and_then(|v| v.as_str().map(|s| s.to_string()))
            .filter(|s| !s.is_empty())
    }
}

fn extract_file_schema(head: &str) -> Option<String> {
    let upper = head.to_ascii_uppercase();
    let idx = upper.find("FILE_SCHEMA")?;
    let slice = &head[idx..];
    let q1 = slice.find('\'')?;
    let rest = &slice[q1 + 1..];
    let q2 = rest.find('\'')?;
    Some(rest[..q2].trim().to_string())
}

fn find_data_section(input: &str) -> Option<usize> {
    let bytes = input.as_bytes();
    let mut i = 0;
    while i + 5 <= bytes.len() {
        if &bytes[i..i + 5] == b"DATA;" {
            return Some(i + 5);
        }
        i += 1;
    }
    None
}

/// Extract the `idx`-th top-level comma-separated argument slice (0-based).
pub fn nth_top_level_arg<'a>(raw: &'a str, target_idx: usize) -> Option<&'a str> {
    let bytes = raw.as_bytes();
    let len = bytes.len();
    let mut depth: i32 = 0;
    let mut in_str = false;
    let mut cur_idx = 0usize;
    let mut start = 0usize;
    let mut i = 0usize;

    while i < len {
        let c = bytes[i];
        if in_str {
            if c == b'\\' {
                if i + 1 < len && bytes[i + 1] == b'\\' {
                    i += 2;
                    continue;
                }
                if i + 3 < len && bytes[i + 1] == b'S' && bytes[i + 2] == b'\\' {
                    i += 4;
                    continue;
                }
            }
            if c == b'\'' {
                if i + 1 < len && bytes[i + 1] == b'\'' {
                    i += 2;
                    continue;
                }
                in_str = false;
            }
            i += 1;
            continue;
        }
        match c {
            b'\'' => {
                in_str = true;
                i += 1;
            }
            b'(' => {
                depth += 1;
                i += 1;
            }
            b')' => {
                depth -= 1;
                i += 1;
            }
            b',' if depth == 0 => {
                if cur_idx == target_idx {
                    return Some(raw[start..i].trim());
                }
                cur_idx += 1;
                start = i + 1;
                i += 1;
            }
            _ => {
                i += 1;
            }
        }
    }
    if cur_idx == target_idx && start <= len {
        let tail = raw[start..len].trim();
        if !tail.is_empty() || target_idx > 0 {
            return Some(tail);
        }
    }
    None
}

/// Split top-level comma-separated arguments without descending into nested lists.
pub fn split_top_level_args<'a>(raw: &'a str) -> Vec<&'a str> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Vec::new();
    }
    let bytes = trimmed.as_bytes();
    let len = bytes.len();
    let mut out = Vec::new();
    let mut depth: i32 = 0;
    let mut in_str = false;
    let mut start = 0usize;
    let mut i = 0usize;

    while i < len {
        let c = bytes[i];
        if in_str {
            if c == b'\\' {
                if i + 1 < len && bytes[i + 1] == b'\\' {
                    i += 2;
                    continue;
                }
                if i + 3 < len && bytes[i + 1] == b'S' && bytes[i + 2] == b'\\' {
                    i += 4;
                    continue;
                }
            }
            if c == b'\'' {
                if i + 1 < len && bytes[i + 1] == b'\'' {
                    i += 2;
                    continue;
                }
                in_str = false;
            }
            i += 1;
            continue;
        }
        match c {
            b'\'' => {
                in_str = true;
                i += 1;
            }
            b'(' => {
                depth += 1;
                i += 1;
            }
            b')' => {
                depth -= 1;
                i += 1;
            }
            b',' if depth == 0 => {
                out.push(trimmed[start..i].trim());
                start = i + 1;
                i += 1;
            }
            _ => {
                i += 1;
            }
        }
    }
    out.push(trimmed[start..len].trim());
    out
}

pub fn parse_arg_list<'a>(raw: &'a str) -> Vec<StepValue<'a>> {
    split_top_level_args(raw)
        .into_iter()
        .map(parse_value)
        .collect()
}

pub fn parse_value<'a>(raw: &'a str) -> StepValue<'a> {
    let s = raw.trim();
    if s.is_empty() || s == "$" {
        return StepValue::Null;
    }
    if s == "*" {
        return StepValue::Derived;
    }
    let bytes = s.as_bytes();
    match bytes[0] {
        b'#' => {
            if let Ok(id) = s[1..].parse::<EntityId>() {
                return StepValue::Ref(id);
            }
            StepValue::Null
        }
        b'\'' if s.len() >= 2 && bytes[s.len() - 1] == b'\'' => {
            let inner = &s[1..s.len() - 1];
            StepValue::Str(decode_step_string(inner))
        }
        b'.' if s.len() >= 2 && bytes[s.len() - 1] == b'.' => {
            StepValue::Enum(&s[1..s.len() - 1])
        }
        b'(' if s.len() >= 2 && bytes[s.len() - 1] == b')' => {
            let inner = &s[1..s.len() - 1];
            StepValue::List(parse_arg_list(inner))
        }
        b'-' | b'+' | b'0'..=b'9' => {
            if s.contains('.') || s.contains('E') || s.contains('e') {
                if let Ok(f) = s.parse::<f64>() {
                    return StepValue::Float(f);
                }
            } else if let Ok(v) = s.parse::<i64>() {
                return StepValue::Int(v);
            }
            if let Ok(f) = s.parse::<f64>() {
                return StepValue::Float(f);
            }
            StepValue::Null
        }
        _ => {
            // Typed value like IFCLENGTHMEASURE(3.5) or IFCLABEL('Foo')
            if let Some(open) = s.find('(') {
                if s.ends_with(')') {
                    let tname = s[..open].trim();
                    let inner = &s[open + 1..s.len() - 1];
                    return StepValue::Typed(tname, Box::new(parse_value(inner)));
                }
            }
            StepValue::Str(Cow::Borrowed(s))
        }
    }
}

/// Decode STEP string escapes: `''` -> `'`, `\X2\XXXX\X0\` -> UTF-8 char.
fn decode_step_string<'a>(s: &'a str) -> Cow<'a, str> {
    if !s.contains("''") && !s.contains("\\X") {
        return Cow::Borrowed(s);
    }
    let mut out = String::with_capacity(s.len());
    let bytes = s.as_bytes();
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'\'' && i + 1 < bytes.len() && bytes[i + 1] == b'\'' {
            out.push('\'');
            i += 2;
        } else if bytes[i] == b'\\' && s[i..].starts_with("\\X2\\") {
            if let Some(end_rel) = s[i + 4..].find("\\X0\\") {
                let hex = &s[i + 4..i + 4 + end_rel];
                let mut h = 0;
                while h + 4 <= hex.len() {
                    if let Ok(code) = u32::from_str_radix(&hex[h..h + 4], 16) {
                        if let Some(ch) = char::from_u32(code) {
                            out.push(ch);
                        }
                    }
                    h += 4;
                }
                i = i + 4 + end_rel + 4;
            } else {
                out.push('\\');
                i += 1;
            }
        } else {
            let ch = s[i..].chars().next().unwrap();
            out.push(ch);
            i += ch.len_utf8();
        }
    }
    Cow::Owned(out)
}

/// Detect the IFC length unit scale factor to convert file coordinates -> METERS.
fn detect_length_scale(model: &StepModel<'_>) -> f64 {
    // Follow IfcProject -> UnitsInContext (attr 8) -> IfcUnitAssignment -> Units (attr 0)
    let mut unit_ids: Vec<EntityId> = Vec::new();
    for &proj_id in model.ids_by_exact_type("IFCPROJECT") {
        if let Some(StepValue::Ref(ua_id)) = model.get_arg(proj_id, 8) {
            if let Some(StepValue::List(list)) = model.get_arg(ua_id, 0) {
                for item in list {
                    if let Some(uid) = item.as_ref() {
                        unit_ids.push(uid);
                    }
                }
            }
        }
    }
    // Fallback: inspect all IFCUNITASSIGNMENT directly
    if unit_ids.is_empty() {
        for &ua_id in model.ids_by_exact_type("IFCUNITASSIGNMENT") {
            if let Some(StepValue::List(list)) = model.get_arg(ua_id, 0) {
                for item in list {
                    if let Some(uid) = item.as_ref() {
                        unit_ids.push(uid);
                    }
                }
            }
        }
    }

    for uid in unit_ids {
        if let Some(scale) = resolve_length_unit_entity(model, uid) {
            return scale;
        }
    }
    1.0
}

fn si_prefix_scale(prefix: Option<&str>) -> f64 {
    match prefix.map(|p| p.to_ascii_uppercase()).as_deref() {
        Some("EXA") => 1e18,
        Some("PETA") => 1e15,
        Some("TERA") => 1e12,
        Some("GIGA") => 1e9,
        Some("MEGA") => 1e6,
        Some("KILO") => 1e3,
        Some("HECTO") => 1e2,
        Some("DECA") => 1e1,
        Some("DECI") => 1e-1,
        Some("CENTI") => 1e-2,
        Some("MILLI") => 1e-3,
        Some("MICRO") => 1e-6,
        Some("NANO") => 1e-9,
        _ => 1.0,
    }
}

fn resolve_length_unit_entity(model: &StepModel<'_>, uid: EntityId) -> Option<f64> {
    let ent = model.get(uid)?;
    let tname = ent.type_name.to_ascii_uppercase();
    if tname == "IFCSIUNIT" {
        // IFCSIUNIT(Dimensions, UnitType, Prefix, Name)
        let args = parse_arg_list(ent.raw_args);
        let unit_type = args.get(1).and_then(|v| v.as_enum())?;
        if unit_type.eq_ignore_ascii_case("LENGTHUNIT") {
            let prefix = args.get(2).and_then(|v| v.as_enum());
            return Some(si_prefix_scale(prefix));
        }
    } else if tname == "IFCCONVERSIONBASEDUNIT" {
        // IFCCONVERSIONBASEDUNIT(Dimensions, UnitType, Name, ConversionFactor)
        let args = parse_arg_list(ent.raw_args);
        let unit_type = args.get(1).and_then(|v| v.as_enum())?;
        if unit_type.eq_ignore_ascii_case("LENGTHUNIT") {
            if let Some(cf_id) = args.get(3).and_then(|v| v.as_ref()) {
                // IFCMEASUREWITHUNIT(ValueComponent, UnitComponent)
                let cf_args = model.parse_args(cf_id);
                let val = cf_args.first().and_then(|v| v.as_f64()).unwrap_or(1.0);
                let base_scale = cf_args
                    .get(1)
                    .and_then(|v| v.as_ref())
                    .and_then(|base_uid| resolve_length_unit_entity(model, base_uid))
                    .unwrap_or(1.0);
                return Some(val * base_scale);
            }
            // Name-based fallback
            let uname = args
                .get(2)
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_ascii_uppercase();
            if uname.contains("FOOT") || uname.contains("FEET") {
                return Some(0.3048);
            }
            if uname.contains("INCH") {
                return Some(0.0254);
            }
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_sparse_entity_ids_above_50m() {
        let step = "\
ISO-10303-21;
HEADER;
FILE_SCHEMA(('IFC2X3'));
ENDSEC;
DATA;
#268437012=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#268437013=IFCUNITASSIGNMENT((#268437012));
#268437014=IFCWALL('0001',$,'W-SPARSE',$,$,$,$,$);
ENDSEC;
END-ISO-10303-21;
";
        let model = StepModel::parse(step).expect("parse sparse IDs");
        assert!(model.get(268437012).is_some());
        let wall = model.get(268437014).expect("sparse wall must be found");
        assert_eq!(wall.type_name, "IFCWALL");
        assert_eq!(model.name(268437014).as_deref(), Some("W-SPARSE"));
    }

    #[test]
    fn test_iso_10303_escape_s_quote_and_backslash() {
        let step = "\
ISO-10303-21;
HEADER;
FILE_SCHEMA(('IFC2X3'));
ENDSEC;
DATA;
#1=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#2=IFCUNITASSIGNMENT((#1));
#3=IFCWALL('0001',$,'A\\S\\'B;C\\\\',$,'desc',$,$,$);
#4=IFCWALL('0002',$,'AFTER',$,$,$,$,$);
ENDSEC;
END-ISO-10303-21;
";
        let model = StepModel::parse(step).expect("parse \\S\\' escape");
        let w3 = model.get(3).expect("entity #3");
        let w4 = model.get(4).expect("entity #4 after \\S\\' must not be lost");
        assert_eq!(w4.type_name, "IFCWALL");
        let args = split_top_level_args(w3.raw_args);
        assert_eq!(args.len(), 8);
        assert_eq!(nth_top_level_arg(w3.raw_args, 4), Some("'desc'"));
    }
}
