//! Desktop portable backup file wrapper around the shared authenticated encryption format.
use crate::invalid;
pub use nexus_knowledge::backup::{seal,open,MAX_BYTES,MAX_ENVELOPE_BYTES};
use std::{fs,io::{self,Read,Write},path::Path};
use zeroize::Zeroizing;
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
    let envelope=read_file(source,MAX_ENVELOPE_BYTES)?;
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
/// Private subprocess protocol: 4-byte big-endian password length, password,
/// then bounded payload until EOF. Binary output only; never log secrets.
pub fn pipe(encrypt:bool)->io::Result<()>{
    let mut input=io::stdin().lock();
    let mut header=[0u8;4];
    input.read_exact(&mut header)?;
    let length=u32::from_be_bytes(header) as usize;
    if !(12..=1024).contains(&length){return Err(invalid("invalid passphrase length"));}
    let mut pass=Zeroizing::new(vec![0u8;length]);
    input.read_exact(&mut *pass)?;
    let limit=if encrypt{MAX_BYTES}else{MAX_ENVELOPE_BYTES};
    let mut payload=Zeroizing::new(Vec::new());
    input.take(limit as u64+1).read_to_end(&mut *payload)?;
    if payload.len()>limit{return Err(invalid("vault payload exceeds limit"));}
    let mut output=io::stdout().lock();
    if encrypt{output.write_all(&seal(&payload,&pass)?)?;}
    else{output.write_all(&open(&payload,&pass)?)?;}
    output.flush()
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
