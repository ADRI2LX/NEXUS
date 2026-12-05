//! Bounded authenticated encryption for portable backup files, not a filesystem encryption layer.
use argon2::{Argon2,Algorithm,Version,Params};
fn invalid(s:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,s)}
fn derive(password:&[u8],salt:&[u8])->io::Result<Zeroizing<[u8;32]>>{
    let mut key=Zeroizing::new([0u8;32]);
    let params=Params::new(65536,3,1,Some(32)).map_err(|_|invalid("KDF parameters"))?;
    Argon2::new(Algorithm::Argon2id,Version::V0x13,params).hash_password_into(password,salt,&mut *key).map_err(|_|invalid("KDF failure"))?;Ok(key)
}
use chacha20poly1305::{XChaCha20Poly1305,XNonce,KeyInit,aead::{Aead,Payload}};
use rand_core::{OsRng,RngCore};
use std::io;
use zeroize::Zeroizing;
const MAGIC:&[u8;8]=b"NEXBAK01";
const HEADER:usize=48;
const TAG:usize=16;
pub const MAX_BYTES:usize=64*1024*1024;
pub const MAX_ENVELOPE_BYTES:usize=MAX_BYTES+HEADER+TAG;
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

#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn rejects_tampering_and_wrong_password(){
        let pass=b"long backup test passphrase";
        let data=seal(b"private signed text",pass).unwrap();
        assert_eq!(&*open(&data,pass).unwrap(),b"private signed text");
        assert!(open(&data,b"wrong passphrase").is_err());
        let mut altered=data;altered[48]^=1;assert!(open(&altered,pass).is_err());
        assert!(seal(b"data",b"short").is_err());
    }
}
