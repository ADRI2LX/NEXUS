//! Bounded authenticated encryption for portable backup files, not a filesystem encryption layer.
use crate::{invalid,keyvault::derive};
use chacha20poly1305::{XChaCha20Poly1305,XNonce,KeyInit,aead::{Aead,Payload}};
use rand_core::{OsRng,RngCore};
use std::{fs,io::{self,Read,Write},path::Path};
use zeroize::Zeroizing;
const MAGIC:&[u8;8]=b"NEXBAK01";
const HEADER:usize=48;
const TAG:usize=16;
pub const MAX_BYTES:usize=64*1024*1024;
fn cipher(password:&[u8],salt:&[u8])->io::Result<XChaCha20Poly1305>{
    if password.len()<12||password.len()>1024{return Err(invalid("passphrase must contain 12–1024 bytes"));}
    let key=derive(password,salt)?;
    XChaCha20Poly1305::new_from_slice(&*key).map_err(|_|invalid("cipher key"))
}
pub fn seal(data:&[u8],password:&[u8])->io::Result<Vec<u8>>{
    if data.len()>MAX_BYTES{return Err(invalid("backup exceeds 64 MiB limit"));}
    let mut salt=[0u8;16];
    let mut nonce=[0u8;24];
    OsRng.try_fill_bytes(&mut salt).map_err(|e|io::Error::other(e.to_string()))?;
    OsRng.try_fill_bytes(&mut nonce).map_err(|e|io::Error::other(e.to_string()))?;
    let cipher=cipher(password,&salt)?;
    let mut header=MAGIC.to_vec();
    header.extend(salt);
    header.extend(nonce);
    let encrypted=cipher.encrypt(XNonce::from_slice(&nonce),Payload{msg:data,aad:&header}).map_err(|_|invalid("backup encryption failed"))?;
    header.extend(encrypted);
    Ok(header)
}
pub fn open(data:&[u8],password:&[u8])->io::Result<Zeroizing<Vec<u8>>>{
    if data.len()<HEADER+TAG||data.len()>MAX_BYTES+HEADER+TAG||!data.starts_with(MAGIC){return Err(invalid("invalid backup envelope"));}
    let cipher=cipher(password,&data[8..24])?;
    let plain=cipher.decrypt(XNonce::from_slice(&data[24..48]),Payload{msg:&data[HEADER..],aad:&data[..HEADER]}).map_err(|_|invalid("wrong passphrase or damaged backup"))?;
    Ok(Zeroizing::new(plain))
}
fn read_file(path:&Path,limit:usize)->io::Result<Zeroizing<Vec<u8>>>{
    if !fs::symlink_metadata(path)?.is_file(){return Err(invalid("input must be a regular file"));}
    let mut data=Zeroizing::new(Vec::new());
    fs::File::open(path)?.take(limit as u64+1).read_to_end(&mut *data)?;
    if data.len()>limit{return Err(invalid("backup exceeds limit"));}
    Ok(data)
}
fn write_new(path:&Path,bytes:&[u8])->io::Result<()>{
    let parent=path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let mut tmp=tempfile::NamedTempFile::new_in(parent)?;
    tmp.write_all(bytes)?;
    tmp.as_file().sync_all()?;
    tmp.persist_noclobber(path).map_err(|e|e.error)?;
    Ok(())
}
pub fn encrypt_file(source:&Path,target:&Path,password:&[u8])->io::Result<()>{
    let plain=read_file(source,MAX_BYTES)?;
    write_new(target,&seal(&plain,password)?)
}
pub fn decrypt_file(source:&Path,target:&Path,password:&[u8])->io::Result<()>{
    let envelope=read_file(source,MAX_BYTES+HEADER+TAG)?;
    write_new(target,&open(&envelope,password)?)
}
pub fn interactive(source:&Path,target:&Path,encrypt:bool)->io::Result<()>{
    let pass=Zeroizing::new(rpassword::prompt_password("Backup passphrase: ")?);
    if encrypt{
        let confirm=Zeroizing::new(rpassword::prompt_password("Confirm passphrase: ")?);
        if *pass!=*confirm{return Err(invalid("passphrases differ"));}
        encrypt_file(source,target,pass.as_bytes())
    }else{decrypt_file(source,target,pass.as_bytes())}
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn authenticated_roundtrip_and_no_overwrite(){
        let t=tempfile::tempdir().unwrap();
        let original=t.path().join("original.zip");
        let encrypted=t.path().join("encrypted");
        let restored=t.path().join("restored.zip");
        let pass=b"long backup test passphrase";
        fs::write(&original,b"private knowledge").unwrap();
        encrypt_file(&original,&encrypted,pass).unwrap();
        decrypt_file(&encrypted,&restored,pass).unwrap();
        assert_eq!(fs::read(&restored).unwrap(),b"private knowledge");
        assert!(write_new(&restored,b"overwrite").is_err());
        let mut bytes=fs::read(&encrypted).unwrap();
        assert!(open(&bytes,b"different passphrase").is_err());
        let last=bytes.len()-1;
        bytes[last]^=1;
        assert!(open(&bytes,pass).is_err());
        assert!(open(b"bad",pass).is_err());
    }
}
