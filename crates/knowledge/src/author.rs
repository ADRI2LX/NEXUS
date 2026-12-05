//! Passphrase-protected local author identity, not a TLS or release signing key.
use crate::{backup,store::Store,Revision,SignedRevision,Capsule};
use ed25519_dalek::SigningKey;
use rand_core::{OsRng,RngCore};
use zeroize::Zeroizing;
use std::{fs,io::{self,Read,Write},path::Path};
const DOMAIN:&[u8;16]=b"NEXUS-AUTHOR-v1\0";
fn invalid(s:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,s)}
pub fn create(path:&Path,pass:&[u8])->io::Result<String>{
    if fs::symlink_metadata(path).is_ok(){return Err(invalid("identity already exists"));}
    let mut seed=Zeroizing::new([0u8;32]);OsRng.try_fill_bytes(&mut *seed).map_err(|e|io::Error::other(e.to_string()))?;
    let key=SigningKey::from_bytes(&seed);
    let mut plain=Zeroizing::new(DOMAIN.to_vec());plain.extend_from_slice(&*seed);
    let data=backup::seal(&plain,pass)?;
    let mut tmp=tempfile::NamedTempFile::new_in(path.parent().ok_or_else(||invalid("missing parent"))?)?;
    tmp.write_all(&data)?;tmp.as_file().sync_all()?;tmp.persist_noclobber(path).map_err(|e|e.error)?;
    Ok(blake3::hash(&key.verifying_key().to_bytes()).to_hex().to_string())
}
fn load(path:&Path,pass:&[u8])->io::Result<SigningKey>{
    if !fs::symlink_metadata(path)?.is_file(){return Err(invalid("invalid identity file"));}
    let mut data=Vec::new();fs::File::open(path)?.take(113).read_to_end(&mut data)?;
    if data.len()!=112{return Err(invalid("invalid identity envelope"));}
    let plain=backup::open(&data,pass)?;
    if plain.len()!=48||!plain.starts_with(DOMAIN){return Err(invalid("wrong identity domain"));}
    let seed:&[u8;32]=plain[16..].try_into().map_err(|_|invalid("identity length"))?;
    Ok(SigningKey::from_bytes(seed))
}
pub fn fingerprint(path:&Path,pass:&[u8])->io::Result<String>{
    Ok(blake3::hash(&load(path,pass)?.verifying_key().to_bytes()).to_hex().to_string())
}
pub fn publish(store:&Store,path:&Path,pass:&[u8],title:&str,text:&str,parent:Option<&str>)->io::Result<String>{
    if title.trim().is_empty()||title.len()>800||title.chars().any(char::is_control)||text.trim().is_empty()||text.len()>128*1024||text.contains('\0'){return Err(invalid("invalid document"));}
    let parents=match parent{
        Some(id)=>{if !store.ancestry(id)?.ancestry_complete{return Err(invalid("complete parent ancestry required"));}vec![id.to_owned()]},
        None=>vec![]
    };
    let key=load(path,pass)?;
    let signed=SignedRevision::sign(Revision{title:title.into(),object:blake3::hash(text.as_bytes()).to_hex().to_string(),parents,sources:vec![]},&key);
    let c=Capsule{format:"nexus-text-capsule-v1".into(),id:signed.id(),signed,text:text.into()};
    store.import(&serde_json::to_vec(&c).map_err(io::Error::other)?)
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn protected_author_and_revision(){
        let t=tempfile::tempdir().unwrap();let path=t.path().join("author");let store=Store::open(&t.path().join("library")).unwrap();
        let pass=b"long author passphrase";let author=create(&path,pass).unwrap();
        assert!(create(&path,pass).is_err());assert!(fingerprint(&path,b"wrong passphrase").is_err());
        assert_eq!(fingerprint(&path,pass).unwrap(),author);
        let first=publish(&store,&path,pass,"Éducation","Maji",None).unwrap();
        let child=publish(&store,&path,pass,"Science","New text",Some(&first)).unwrap();
        assert_eq!(store.read(&child).unwrap().author,author);
        assert!(store.ancestry(&child).unwrap().ancestry_complete);
        assert!(publish(&store,&path,b"wrong passphrase","Invalid","Text",None).is_err());
        assert_eq!(store.list().unwrap().len(),2);
    }
}
