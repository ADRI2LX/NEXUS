use std::{env,fs,io::{self,Read},path::Path,net::{TcpListener,SocketAddr}};
use nexus::{history::History,knowledge::{Revision,SignedRevision},identity,network,search};
fn err(msg:&str)->io::Error { io::Error::new(io::ErrorKind::InvalidInput,msg) }
fn history(root:&str)->io::Result<History>{
    let root=Path::new(root);
    let h=History{objects:root.join("objects"),revisions:root.join("revisions")};
    fs::create_dir_all(&h.objects)?;
    fs::create_dir_all(&h.revisions)?;
    Ok(h)
}
fn read_file(path:&str)->io::Result<Vec<u8>>{
    let mut bytes=Vec::new();
    fs::File::open(path)?.take(nexus::MAX_OBJECT_BYTES as u64+1).read_to_end(&mut bytes)?;
    if bytes.len()>nexus::MAX_OBJECT_BYTES {return Err(err("file exceeds limit"));}
    Ok(bytes)
}
fn json<T:serde::Serialize>(data:&T)->io::Result<()>{
    println!("{}",serde_json::to_string_pretty(data).map_err(io::Error::other)?);
    Ok(())
}
fn addr(value:&str)->io::Result<SocketAddr>{value.parse().map_err(|_|err("expected IP:port"))}
fn main()->io::Result<()>{
    let args:Vec<String>=env::args().collect();
    match args.as_slice(){
        [_,cmd,root,file] if cmd=="add"=>println!("{}",nexus::put(Path::new(root),&read_file(file)?)?),
        [_,cmd,root] if cmd=="list"=>{for id in nexus::list(Path::new(root))?{println!("{id}");}},
        [_,cmd,src,dst] if cmd=="sync"=>println!("Copied {} objects",nexus::sync(Path::new(src),Path::new(dst))?),
        [_,cmd,key] if cmd=="keygen"=>println!("{}",identity::fingerprint(&identity::generate(Path::new(key))?)),
        [_,cmd,root,key,title,file,rest @ ..] if cmd=="publish"=>{
            let h=history(root)?;
            let mut parents=Vec::new();
            let mut sources=Vec::new();
            for pair in rest.chunks(2){
                if pair.len()!=2{return Err(err("expected --parent ID or --source URL"));}
                match pair[0].as_str(){
                    "--parent"=>parents.push(pair[1].clone()),
                    "--source"=>sources.push(pair[1].clone()),
                    _=>return Err(err("unknown publish option")),
                }
            }
            let object=nexus::put(&h.objects,&read_file(file)?)?;
            let signed=SignedRevision::sign(Revision{title:title.clone(),object,parents,sources},&identity::load(Path::new(key))?);
            println!("{}",h.append(&signed)?);
        },
        [_,cmd,root,id] if cmd=="inspect"=>json(&history(root)?.read(id)?)?,
        [_,cmd,root] if cmd=="heads"=>json(&history(root)?.heads()?)?,
        [_,cmd,root,query] if cmd=="search"=>json(&search::search(&history(root)?,query,20)?)?,
        [_,cmd,src,dst] if cmd=="sync-history"=>println!("Imported {} revisions",history(dst)?.import(&history(src)?)?),
        [_,cmd,root,ip] if cmd=="serve-public"=>{
            eprintln!("WARNING: public unencrypted read-only store; never use private content.");
            network::serve(TcpListener::bind(addr(ip)?)?,Path::new(root))?;
        },
        [_,cmd,root,ip] if cmd=="pull"=>println!("Copied {} objects",network::pull(addr(ip)?,Path::new(root))?),
        _=>return Err(err("Usage: nexus add STORE FILE | list STORE | sync SOURCE DEST | keygen KEY | publish LIB KEY TITLE FILE [--parent ID] [--source URL] | inspect LIB ID | heads LIB | search LIB QUERY | sync-history SOURCE DEST | serve-public STORE IP:PORT | pull STORE IP:PORT")),
    }
    Ok(())
}
