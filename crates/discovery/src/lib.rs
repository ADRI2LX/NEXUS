//! Opt-in IPv4 LAN discovery with fresh signed challenges.
//! Proof of key possession is not a trust decision or TLS authentication.
fn invalid(msg:&str)->io::Error{io::Error::new(io::ErrorKind::InvalidData,msg)}
use ed25519_dalek::{Signature,SigningKey,Signer,VerifyingKey};
use rand_core::{OsRng,RngCore};
use serde::Serialize;
use std::{io,net::{Ipv4Addr,SocketAddr,SocketAddrV4,UdpSocket},time::{Duration,Instant},collections::BTreeMap};
const QUERY:&[u8;8]=b"NEXDISC2";
const OFFER:&[u8;8]=b"NEXOFR02";
const QUERY_LEN:usize=192;
const OFFER_LEN:usize=170;
fn local(ip:Ipv4Addr)->bool{ip.is_private()||ip.is_loopback()||ip.is_link_local()}
fn challenge(nonce:&[u8;32])->[u8;QUERY_LEN]{
    let mut data=[0;QUERY_LEN];data[..8].copy_from_slice(QUERY);data[8..40].copy_from_slice(nonce);data
}
fn offer(query:&[u8],port:u16,cert:&[u8;32],key:&SigningKey)->io::Result<[u8;OFFER_LEN]>{
    if query.len()!=QUERY_LEN||&query[..8]!=QUERY||query[40..].iter().any(|x|*x!=0)||port==0{return Err(invalid("invalid discovery query"));}
    let mut data=[0;OFFER_LEN];
    data[..8].copy_from_slice(OFFER);data[8..40].copy_from_slice(&query[8..40]);
    data[40..42].copy_from_slice(&port.to_be_bytes());data[42..74].copy_from_slice(&key.verifying_key().to_bytes());data[74..106].copy_from_slice(cert);
    let sig=key.sign(&data[..106]).to_bytes();data[106..].copy_from_slice(&sig);Ok(data)
}
#[derive(Debug,Serialize)]
pub struct Peer{
    pub endpoint:String,
    pub identity_fingerprint:String,
    pub certificate_fingerprint:String,
    pub challenge_verified:bool,
    pub trusted:bool,
}
fn decode(data:&[u8],nonce:&[u8;32],ip:Ipv4Addr)->io::Result<Peer>{
    if data.len()!=OFFER_LEN||&data[..8]!=OFFER||&data[8..40]!=nonce||!local(ip){return Err(invalid("invalid or stale discovery response"));}
    let port=u16::from_be_bytes(data[40..42].try_into().unwrap());
    if port==0{return Err(invalid("invalid port"));}
    let public:[u8;32]=data[42..74].try_into().unwrap();
    let key=VerifyingKey::from_bytes(&public).map_err(|_|invalid("invalid discovery key"))?;
    let sig=Signature::from_slice(&data[106..]).map_err(|_|invalid("invalid discovery signature"))?;
    key.verify_strict(&data[..106],&sig).map_err(|_|invalid("invalid discovery signature"))?;
    Ok(Peer{endpoint:SocketAddrV4::new(ip,port).to_string(),identity_fingerprint:blake3::hash(&public).to_hex().to_string(),certificate_fingerprint:data[74..106].iter().map(|x|format!("{x:02x}")).collect::<Vec<_>>().join(""),challenge_verified:true,trusted:false})
}
pub fn serve(socket:UdpSocket,port:u16,cert:[u8;32],key:&SigningKey)->io::Result<()>{
    if port==0{return Err(invalid("invalid TLS port"));}
    match socket.local_addr()?{SocketAddr::V4(a) if local(*a.ip())||a.ip().is_unspecified()=>{},_=>return Err(invalid("IPv4 LAN bind required"))}
    let mut buf=[0;QUERY_LEN+1];
    loop{
        let (n,peer)=socket.recv_from(&mut buf)?;
        let SocketAddr::V4(peer)=peer else{continue};
        if !local(*peer.ip()){continue;}
        if let Ok(response)=offer(&buf[..n],port,&cert,key){
            socket.send_to(&response,peer)?;
            // Global bound on signature/response rate. Response smaller than request.
            std::thread::sleep(Duration::from_millis(50));
        }
    }
}
pub fn scan(target:SocketAddrV4,seconds:u64)->io::Result<Vec<Peer>>{
    if target.port()==0||!(1..=5).contains(&seconds)||(!local(*target.ip())&&*target.ip()!=Ipv4Addr::BROADCAST){return Err(invalid("use private/loopback/link-local IPv4 or limited broadcast and 1–5 seconds"));}
    let socket=UdpSocket::bind("0.0.0.0:0")?;socket.set_broadcast(true)?;
    let mut nonce=[0;32];OsRng.try_fill_bytes(&mut nonce).map_err(|e|io::Error::other(e.to_string()))?;
    socket.send_to(&challenge(&nonce),target)?;
    let end=Instant::now()+Duration::from_secs(seconds);
    let mut buf=[0;OFFER_LEN+1];let mut peers=BTreeMap::new();
    for _ in 0..256{
        let remaining=end.saturating_duration_since(Instant::now());if remaining.is_zero(){break;}
        socket.set_read_timeout(Some(remaining))?;
        match socket.recv_from(&mut buf){
            Ok((n,SocketAddr::V4(peer))) if peer.port()==target.port()&&(*target.ip()==Ipv4Addr::BROADCAST||peer.ip()==target.ip())=>{
                if let Ok(p)=decode(&buf[..n],&nonce,*peer.ip()){
                    peers.insert((p.endpoint.clone(),p.identity_fingerprint.clone(),p.certificate_fingerprint.clone()),p);
                    if peers.len()>=64{break;}
                }
            },
            Ok(_)=>{},
            Err(e) if matches!(e.kind(),io::ErrorKind::TimedOut|io::ErrorKind::WouldBlock)=>break,
            Err(e)=>return Err(e)
        }
    }
    Ok(peers.into_values().collect())
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn signed_challenge_and_tamper(){
        let key=SigningKey::from_bytes(&[7;32]);let nonce=[8;32];let cert=[9;32];
        let response=offer(&challenge(&nonce),7878,&cert,&key).unwrap();
        let p=decode(&response,&nonce,Ipv4Addr::LOCALHOST).unwrap();
        assert_eq!(p.endpoint,"127.0.0.1:7878");assert!(p.challenge_verified&&!p.trusted);
        assert_eq!(p.certificate_fingerprint,"09".repeat(32));
        assert!(decode(&response,&[0;32],Ipv4Addr::LOCALHOST).is_err());
        for i in [0,40,42,74,106]{let mut bad=response;bad[i]^=1;assert!(decode(&bad,&nonce,Ipv4Addr::LOCALHOST).is_err());}
        assert!(decode(&response,&nonce,Ipv4Addr::new(8,8,8,8)).is_err());
        assert!(offer(b"short",7878,&cert,&key).is_err());
    }
    #[test]
    fn real_udp_discovery(){
        let sock=UdpSocket::bind("127.0.0.1:0").unwrap();sock.set_read_timeout(Some(Duration::from_secs(3))).unwrap();
        let target=match sock.local_addr().unwrap(){SocketAddr::V4(a)=>a,_=>unreachable!()};
        let worker=std::thread::spawn(move||{
            let mut buf=[0;QUERY_LEN+1];let(n,peer)=sock.recv_from(&mut buf).unwrap();
            let key=SigningKey::from_bytes(&[10;32]);
            sock.send_to(&offer(&buf[..n],8787,&[11;32],&key).unwrap(),peer).unwrap();
        });
        let peers=scan(target,1).unwrap();worker.join().unwrap();
        assert_eq!(peers.len(),1);assert_eq!(peers[0].endpoint,"127.0.0.1:8787");assert!(!peers[0].trusted);
    }
}

/// Bounded unicast-only discovery intended for mobile clients.
/// Broadcast requires platform-specific permissions; do not silently enable it.
pub fn scan_mobile(target:&str)->io::Result<Vec<Peer>>{
    if target.len()>64{return Err(invalid("invalid endpoint"));}
    let addr:SocketAddrV4=target.parse().map_err(|_|invalid("expected private IPv4:port"))?;
    if !local(*addr.ip())||addr.port()==0{return Err(invalid("private IPv4 unicast required"));}
    scan(addr,2)
}
#[cfg(test)]
mod mobile_tests{
    use super::*;
    #[test]
    fn mobile_rejects_public_broadcast_and_invalid(){
        for target in ["255.255.255.255:45879","8.8.8.8:45879","localhost:45879","127.0.0.1:0","::1","0.0.0.0:45879"]{assert!(scan_mobile(target).is_err());}
    }
}
