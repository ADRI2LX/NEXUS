//! Local key creation. Keep private files outside shared object stores.
use ed25519_dalek::SigningKey;
use rand_core::{OsRng,RngCore};
use std::{fs, io::{self,Write}, path::Path};
pub fn generate(path: &Path) -> io::Result<[u8;32]> {
    let mut secret=[0u8;32];
    OsRng.try_fill_bytes(&mut secret).map_err(|e| io::Error::other(e.to_string()))?;
    let key=SigningKey::from_bytes(&secret);
    let parent=path.parent().filter(|p| !p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let mut file=tempfile::NamedTempFile::new_in(parent)?;
    file.write_all(&secret)?;
    file.as_file().sync_all()?;
    file.persist_noclobber(path).map_err(|e| e.error)?;
    Ok(key.verifying_key().to_bytes())
}
pub fn load(path:&Path)->io::Result<SigningKey>{
    let bytes=fs::read(path)?;
    let secret:[u8;32]=bytes.try_into().map_err(|_|crate::invalid("invalid key length"))?;
    Ok(SigningKey::from_bytes(&secret))
}
pub fn fingerprint(key:&[u8;32])->String { blake3::hash(key).to_hex().to_string() }
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn key_roundtrip_and_no_overwrite(){
        let dir=tempfile::tempdir().unwrap();
        let path=dir.path().join("key");
        let public=generate(&path).unwrap();
        assert_eq!(load(&path).unwrap().verifying_key().to_bytes(),public);
        assert!(generate(&path).is_err());
    }
}
