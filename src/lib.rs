pub mod peers;
pub mod discovery;
pub mod mobile;
pub mod experiment;
pub mod exchange;
pub mod backup;
pub mod vector;
pub mod keyvault;
pub mod graph;
pub mod library;
pub mod library_vault;
pub mod reader;
pub mod attachments;
pub mod claims;
pub mod catalog;
pub mod collaboration;
pub mod audit;
pub mod chunks;
pub mod secure_network;
pub mod sandbox;
pub mod trust;
pub mod evidence;
pub mod verify;
pub mod network;
pub mod identity;
pub mod search;
pub mod knowledge;
pub mod provenance;
pub mod history;
use std::{fs, io::{self, Read, Write}, path::Path};

pub const MAX_OBJECT_BYTES: usize = 64 * 1024 * 1024;
fn invalid(msg: &str) -> io::Error { io::Error::new(io::ErrorKind::InvalidData, msg) }
fn valid_id(id: &str) -> bool {
    id.len() == 64 && id.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
pub fn put(root: &Path, data: &[u8]) -> io::Result<String> {
    if data.len() > MAX_OBJECT_BYTES { return Err(invalid("object exceeds size limit")); }
    fs::create_dir_all(root)?;
    let id = blake3::hash(data).to_hex().to_string();
    let path = root.join(&id);
    if fs::symlink_metadata(&path).is_ok() { get(root, &id)?; return Ok(id); }
    let mut temp = tempfile::NamedTempFile::new_in(root)?;
    temp.write_all(data)?;
    temp.as_file().sync_all()?;
    match temp.persist_noclobber(&path) {
        Ok(_) => {},
        Err(e) if e.error.kind() == io::ErrorKind::AlreadyExists => { get(root, &id)?; },
        Err(e) => return Err(e.error),
    }
    Ok(id)
}
pub fn get(root: &Path, id: &str) -> io::Result<Vec<u8>> {
    if !valid_id(id) { return Err(invalid("invalid object ID")); }
    let path = root.join(id);
    let meta = fs::symlink_metadata(&path)?;
    if !meta.is_file() || meta.len() > MAX_OBJECT_BYTES as u64 { return Err(invalid("invalid object file")); }
    let mut data = Vec::new();
    fs::File::open(path)?.take(MAX_OBJECT_BYTES as u64 + 1).read_to_end(&mut data)?;
    if data.len() > MAX_OBJECT_BYTES || blake3::hash(&data).to_hex().as_str() != id {
        return Err(invalid("object integrity failure"));
    }
    Ok(data)
}
pub fn list(root: &Path) -> io::Result<Vec<String>> {
    let mut ids = Vec::new();
    for entry in fs::read_dir(root)? {
        let entry = entry?;
        let id = entry.file_name().to_string_lossy().into_owned();
        if !valid_id(&id) { continue; }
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
        if fs::symlink_metadata(destination.join(&id)).is_ok() { get(destination, &id)?; }
        else { put(destination, &data)?; copied += 1; }
    }
    Ok(copied)
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn storage_and_sync() {
        let base = tempfile::tempdir().unwrap();
        let a = base.path().join("a");
        let b = base.path().join("b");
        let id = put(&a, b"knowledge").unwrap();
        assert_eq!(put(&a, b"knowledge").unwrap(), id);
        assert_eq!(get(&a, &id).unwrap(), b"knowledge");
        assert_eq!(sync(&a, &b).unwrap(), 1);
        assert_eq!(sync(&a, &b).unwrap(), 0);
        fs::write(b.join(&id), b"tampered").unwrap();
        assert!(get(&b, &id).is_err());
        assert!(get(&a, "../secret").is_err());
    }
    #[cfg(unix)]
    #[test]
    fn rejects_symlink_objects() {
        let tmp = tempfile::tempdir().unwrap();
        let id = blake3::hash(b"data").to_hex().to_string();
        let target = tmp.path().join("target");
        fs::write(&target, b"data").unwrap();
        std::os::unix::fs::symlink(target, tmp.path().join(&id)).unwrap();
        assert!(get(tmp.path(), &id).is_err());
    }
}
