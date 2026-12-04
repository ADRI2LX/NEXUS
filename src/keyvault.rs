//! Password-protected signing keys: Argon2id and XChaCha20-Poly1305.
use argon2::{Argon2,Algorithm,Version,Params};
use chacha20poly1305::{XChaCha20Poly1305,XNonce,KeyInit,aead::{Aead,Payload}};
use ed25519_dalek::SigningKey;
use rand_core::{OsRng,RngCore};
use zeroize::Zeroizing;
use std::{io::{self,Read,Write},fs,path::Path};
const MAGIC:&[u8;8]=b"NEXKEY01";
const SIZE:usize=8+16+24+32+16;
fn invalid(s:&str)->io::Error{crate::invalid(s)}
pub(crate) fn derive(password:&[u8],salt:&[u8])->io::Result<Zeroizing<[u8;32]>>{
    let mut key=Zeroizing::new([0u8;32]);
    let params=Params::new(65536,3,1,Some(32)).map_err(|_|invalid("KDF parameters"))?;
    Argon2::new(Algorithm::Argon2id,Version::V0x13,params).hash_password_into(password,salt,&mut *key).map_err(|_|invalid("KDF failure"))?;
    Ok(key)
}
pub fn seal(key:&SigningKey,password:&[u8])->io::Result<Vec<u8>>{
    if password.len()<12||password.len()>1024{return Err(invalid("passphrase must contain 12–1024 bytes"));}
    let mut salt=[0u8;16];
    let mut nonce=[0u8;24];
    OsRng.try_fill_bytes(&mut salt).map_err(|e|io::Error::other(e.to_string()))?;
    OsRng.try_fill_bytes(&mut nonce).map_err(|e|io::Error::other(e.to_string()))?;
    let derived=derive(password,&salt)?;
    let cipher=XChaCha20Poly1305::new_from_slice(&*derived).map_err(|_|invalid("cipher key"))?;
    let mut header=MAGIC.to_vec();
    header.extend(salt);
    header.extend(nonce);
    let secret=Zeroizing::new(key.to_bytes());
    let data=cipher.encrypt(XNonce::from_slice(&nonce),Payload{msg:&*secret,aad:&header}).map_err(|_|invalid("encryption failed"))?;
    header.extend(data);
    Ok(header)
}
pub fn open(bytes:&[u8],password:&[u8])->io::Result<SigningKey>{
    if bytes.len()!=SIZE||!bytes.starts_with(MAGIC)||password.len()>1024{return Err(invalid("invalid protected key envelope"));}
    let derived=derive(password,&bytes[8..24])?;
    let cipher=XChaCha20Poly1305::new_from_slice(&*derived).map_err(|_|invalid("cipher key"))?;
    let plain=Zeroizing::new(cipher.decrypt(XNonce::from_slice(&bytes[24..48]),Payload{msg:&bytes[48..],aad:&bytes[..48]}).map_err(|_|invalid("wrong passphrase or damaged key"))?);
    let secret:&[u8;32]=plain.as_slice().try_into().map_err(|_|invalid("invalid secret"))?;
    Ok(SigningKey::from_bytes(secret))
}
fn read_bounded(path:&Path)->io::Result<Zeroizing<Vec<u8>>>{
    if !fs::symlink_metadata(path)?.is_file(){return Err(invalid("not a regular key file"));}
    let mut data=Zeroizing::new(Vec::new());
    fs::File::open(path)?.take((SIZE+1) as u64).read_to_end(&mut *data)?;
    Ok(data)
}
pub fn load_interactive(path:&Path)->io::Result<SigningKey>{
    let data=read_bounded(path)?;
    if data.len()==32{
        let secret:&[u8;32]=data.as_slice().try_into().map_err(|_|invalid("invalid key"))?;
        return Ok(SigningKey::from_bytes(secret));
    }
    if !data.starts_with(MAGIC)||data.len()!=SIZE{return Err(invalid("invalid key file"));}
    let password=Zeroizing::new(rpassword::prompt_password("Signing key passphrase: ")?);
    open(&data,password.as_bytes())
}
pub fn generate_protected(path:&Path)->io::Result<[u8;32]>{
    let password=Zeroizing::new(rpassword::prompt_password("New passphrase (at least 12 bytes): ")?);
    let confirm=Zeroizing::new(rpassword::prompt_password("Confirm passphrase: ")?);
    if *password!=*confirm{return Err(invalid("passphrases differ"));}
    let mut secret=Zeroizing::new([0u8;32]);
    OsRng.try_fill_bytes(&mut *secret).map_err(|e|io::Error::other(e.to_string()))?;
    let key=SigningKey::from_bytes(&secret);
    let data=seal(&key,password.as_bytes())?;
    let parent=path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
    let mut tmp=tempfile::NamedTempFile::new_in(parent)?;
    tmp.write_all(&data)?;
    tmp.as_file().sync_all()?;
    tmp.persist_noclobber(path).map_err(|e|e.error)?;
    Ok(key.verifying_key().to_bytes())
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn roundtrip_and_tamper(){
        let key=SigningKey::from_bytes(&[42;32]);
        let pass=b"long test passphrase";
        let mut envelope=seal(&key,pass).unwrap();
        assert_eq!(open(&envelope,pass).unwrap().verifying_key(),key.verifying_key());
        assert!(open(&envelope,b"wrong password").is_err());
        envelope[SIZE-1]^=1;
        assert!(open(&envelope,pass).is_err());
        assert!(seal(&key,b"short").is_err());
    }
}
