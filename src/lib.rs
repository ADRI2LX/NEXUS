pub mod knowledge;
pub mod provenance;

use std::{fs, io, path::Path};

fn invalid(msg: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, msg)
}
pub fn put(root: &Path, data: &[u8]) -> io::Result<String> {
    fs::create_dir_all(root)?;
    let id = blake3::hash(data).to_hex().to_string();
    let path = root.join(&id);
    if path.exists() {
        get(root, &id)?;
    } else {
        fs::write(path, data)?;
    }
    Ok(id)
}
pub fn get(root: &Path, id: &str) -> io::Result<Vec<u8>> {
    if id.len() != 64 || !id.bytes().all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase()) {
        return Err(invalid("invalid object ID"));
    }
    let data = fs::read(root.join(id))?;
    if blake3::hash(&data).to_hex().as_str() != id {
        return Err(invalid("object integrity failure"));
    }
    Ok(data)
}
pub fn list(root: &Path) -> io::Result<Vec<String>> {
    let mut ids = Vec::new();
    for entry in fs::read_dir(root)? {
        let entry = entry?;
        if !entry.file_type()?.is_file() { continue; }
        let id = entry.file_name().to_string_lossy().into_owned();
        get(root, &id)?;
        ids.push(id);
    }
    ids.sort();
    Ok(ids)
}
pub fn sync(source: &Path, destination: &Path) -> io::Result<usize> {
    fs::create_dir_all(destination)?;
    let mut copied = 0;
    for id in list(source)? {
        let data = get(source, &id)?;
        if !destination.join(&id).exists() {
            put(destination, &data)?;
            copied += 1;
        } else { get(destination, &id)?; }
    }
    Ok(copied)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn storage_and_sync() {
        let base = std::env::temp_dir().join(format!("nexus-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        let a = base.join("a");
        let b = base.join("b");
        let id = put(&a, b"knowledge").unwrap();
        assert_eq!(get(&a, &id).unwrap(), b"knowledge");
        assert_eq!(sync(&a, &b).unwrap(), 1);
        assert_eq!(sync(&a, &b).unwrap(), 0);
        fs::write(b.join(&id), b"tampered").unwrap();
        assert!(get(&b, &id).is_err());
        assert!(get(&a, "../secret").is_err());
        fs::remove_dir_all(base).unwrap();
    }
}
