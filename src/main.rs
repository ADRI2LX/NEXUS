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
fn separate_histories(staging:&str,destination:&str)->io::Result<(History,History)>{
    fs::create_dir_all(staging)?;
    fs::create_dir_all(destination)?;
    let source=fs::canonicalize(staging)?;
    let target=fs::canonicalize(destination)?;
    if source.starts_with(&target)||target.starts_with(&source){return Err(err("staging and destination must be separate, non-nested directories"));}
    let stage=history(staging)?;
    let dest=history(destination)?;
    for x in [&stage.objects,&stage.revisions] {
        for y in [&dest.objects,&dest.revisions] {
            let x=fs::canonicalize(x)?;
            let y=fs::canonicalize(y)?;
            if x.starts_with(&y)||y.starts_with(&x){return Err(err("overlapping object or revision directories"));}
        }
    }
    Ok((stage,dest))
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
fn release_digest(path:&Path)->io::Result<(u64,String)>{
    if !fs::symlink_metadata(path)?.is_file(){return Err(err("package must be a regular file"));}
    let mut f=fs::File::open(path)?;let mut h=blake3::Hasher::new();let mut n=0u64;let mut buf=[0;65536];
    loop{let got=f.read(&mut buf)?;if got==0{break;}n+=got as u64;if n>2*1024*1024*1024{return Err(err("package too large"));}h.update(&buf[..got]);}
    Ok((n,h.finalize().to_hex().to_string()))
}
fn release_manifest(path:&str)->io::Result<Vec<u8>>{
    let mut data=Vec::new();fs::File::open(path)?.take(nexus::knowledge::update::MAX_MANIFEST as u64+1).read_to_end(&mut data)?;Ok(data)
}
fn main()->io::Result<()>{
    let args:Vec<String>=env::args().collect();
    match args.as_slice(){
        [_,cmd,bundle,plan] if cmd=="evaluate-text-learning"=>{
            let mut data=Vec::new();fs::File::open(bundle)?.take(nexus::knowledge::bundle::MAX_BUNDLE as u64+1).read_to_end(&mut data)?;
            let dir=tempfile::tempdir()?;let store=nexus::knowledge::store::Store::open(dir.path())?;store.import_bundle(&data)?;
            let mut input=Vec::new();fs::File::open(plan)?.take(65537).read_to_end(&mut input)?;
            json(&nexus::knowledge::learning::evaluate(&store,&input)?)?;
        },
        [_,cmd,expression] if cmd=="scientific"=>println!("{}",nexus_compute::science::evaluate(expression)?),
        [_,cmd,file,profile,pin] if cmd=="serve-profile-bundle"||cmd=="serve-confirmed-bundle"=>{
            let mut data=Vec::new();fs::File::open(file)?.take(nexus::knowledge::bundle::MAX_BUNDLE as u64+1).read_to_end(&mut data)?;
            let mut p=Vec::new();fs::File::open(profile)?.take(nexus::knowledge::transfer::MAX_PROFILE as u64+1).read_to_end(&mut p)?;
            let confirmed=nexus::knowledge::transfer::serve_profile_report(&nexus::knowledge::transfer::SenderProfile::parse(&p)?,&data,pin)?;
            if cmd=="serve-confirmed-bundle"{json(&serde_json::json!({"sent":true,"receiver_save_reported":confirmed}))?;}
        },
        [_,cmd,file,bind,ca,cert,key,pin] if cmd=="serve-text-bundle"=>{
            let mut data=Vec::new();fs::File::open(file)?.take(nexus::knowledge::bundle::MAX_BUNDLE as u64+1).read_to_end(&mut data)?;
            nexus::knowledge::transfer::serve_one(TcpListener::bind(addr(bind)?)?,&data,&fs::read_to_string(ca)?,&fs::read_to_string(cert)?,&fs::read_to_string(key)?,pin)?;
        },
        [_,cmd,profile,pin,out] if cmd=="receive-text-bundle"||cmd=="receive-confirmed-bundle"=>{
            use std::io::Write;
            let mut p=Vec::new();fs::File::open(profile)?.take(nexus::knowledge::transfer::MAX_PROFILE as u64+1).read_to_end(&mut p)?;
            let profile=nexus::knowledge::transfer::Profile::parse(&p)?;
            let save=|data:&[u8]|->io::Result<nexus::knowledge::bundle::Report>{
                let path=Path::new(out);let parent=path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
                let mut tmp=tempfile::NamedTempFile::new_in(parent)?;tmp.write_all(data)?;tmp.as_file().sync_all()?;tmp.persist_noclobber(path).map_err(|e|e.error)?;
                nexus::knowledge::bundle::Bundle::parse(data)?.validate()
            };
            if cmd=="receive-confirmed-bundle"{
                let (report,ack)=nexus::knowledge::transfer::receive_saved(&profile,pin,save)?;
                json(&serde_json::json!({"documents":report.documents,"missing_parents":report.missing_parents,"ancestry_complete":report.ancestry_complete,"receipt_sent":ack}))?;
            }else{json(&save(&nexus::knowledge::transfer::receive(&profile,pin)?)?)?;}
        },
        [_,cmd,root,out,ids @ ..] if cmd=="export-text-bundle"=>{
            use std::io::Write;
            let h=history(root)?;
            let mut selected=std::collections::BTreeSet::new();
            for id in ids{selected.insert(id.clone());selected.extend(h.ancestors(id)?);if selected.len()>nexus::knowledge::bundle::MAX_ENTRIES{return Err(err("too many ancestors"));}}
            let mut capsules=Vec::new();let mut total=0;
            for id in selected{
                let signed=h.read(&id)?;
                let text=String::from_utf8(nexus::get(&h.objects,&signed.revision.object)?).map_err(io::Error::other)?;
                total+=text.len();if total>nexus::knowledge::bundle::MAX_BUNDLE{return Err(err("bundle too large"));}
                capsules.push(nexus::knowledge::Capsule{format:"nexus-text-capsule-v1".into(),id,signed,text});
            }
            let data=nexus::knowledge::bundle::Bundle{format:"nexus-text-bundle-v1".into(),capsules}.encode()?;
            let path=Path::new(out);let parent=fs::canonicalize(path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new(".")))?;
            if parent.starts_with(fs::canonicalize(root)?){return Err(err("export outside library"));}
            let mut tmp=tempfile::NamedTempFile::new_in(parent)?;tmp.write_all(&data)?;tmp.as_file().sync_all()?;tmp.persist_noclobber(path).map_err(|e|e.error)?;
        },
        [_,cmd,file] if cmd=="inspect-text-bundle"=>{
            let mut data=Vec::new();fs::File::open(file)?.take(nexus::knowledge::bundle::MAX_BUNDLE as u64+1).read_to_end(&mut data)?;
            json(&nexus::knowledge::bundle::Bundle::parse(&data)?.validate()?)?;
        },
        [_,cmd,root,file] if cmd=="import-text-bundle"=>{
            let mut data=Vec::new();fs::File::open(file)?.take(nexus::knowledge::bundle::MAX_BUNDLE as u64+1).read_to_end(&mut data)?;
            let b=nexus::knowledge::bundle::Bundle::parse(&data)?;
            if !b.validate()?.ancestry_complete{return Err(err("complete ancestry required for desktop history import"));}
            let tmp=tempfile::tempdir()?;let stage=history(tmp.path().to_str().ok_or_else(||err("invalid temporary path"))?)?;
            let mut pending=b.capsules;
            while !pending.is_empty(){
                let mut next=Vec::new();let before=pending.len();
                for c in pending{
                    if c.signed.revision.parents.iter().all(|p|stage.read(p).is_ok()){
                        nexus::put(&stage.objects,c.text.as_bytes())?;stage.append(&c.signed)?;
                    }else{next.push(c);}
                }
                if next.len()==before{return Err(err("missing ancestors"));}
                pending=next;
            }
            println!("Imported {} revisions",history(root)?.import(&stage)?);
        },
        [_,cmd,key,version,platform,artifact,out] if cmd=="sign-update"=>{
            use std::io::Write;
            let path=Path::new(artifact);let (bytes,blake3)=release_digest(path)?;
            let release=nexus::knowledge::update::Release{version:version.clone(),platform:platform.clone(),artifact:path.file_name().and_then(|s|s.to_str()).ok_or_else(||err("invalid filename"))?.into(),bytes,blake3};
            let manifest=nexus::knowledge::update::Manifest::sign(release,&nexus::keyvault::load_interactive(Path::new(key))?).ok_or_else(||err("invalid release"))?;
            let path=Path::new(out);let parent=path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
            let mut tmp=tempfile::NamedTempFile::new_in(parent)?;tmp.write_all(&serde_json::to_vec_pretty(&manifest).map_err(io::Error::other)?)?;tmp.as_file().sync_all()?;tmp.persist_noclobber(path).map_err(|e|e.error)?;
        },
        [_,cmd,file,pin,current,platform] if cmd=="check-update"=>{
            json(&nexus::knowledge::update::check(&release_manifest(file)?,pin,current,platform).ok_or_else(||err("invalid or untrusted update manifest"))?)?;
        },
        [_,cmd,file,pin,current,platform,artifact] if cmd=="verify-update-package"=>{
            json(&nexus::knowledge::update::verify_file(&release_manifest(file)?,pin,current,platform,Path::new(artifact)).ok_or_else(||err("invalid or mismatched update package"))?)?;
        },
        [_,cmd,root,id,out] if cmd=="export-signed-text"=>{
            use std::io::Write;
            let h=history(root)?;
            let signed=h.read(id)?;
            let text=String::from_utf8(nexus::get(&h.objects,&signed.revision.object)?).map_err(io::Error::other)?;
            let capsule=nexus::knowledge::Capsule{format:"nexus-text-capsule-v1".into(),id:id.clone(),signed,text};
            if !capsule.verify(){return Err(err("only bounded ordinary signed text can be exported"));}
            let data=serde_json::to_vec(&capsule).map_err(io::Error::other)?;
            if data.len()>nexus::knowledge::MAX_CAPSULE{return Err(err("capsule exceeds limit"));}
            let path=Path::new(out);
            let parent=path.parent().filter(|p|!p.as_os_str().is_empty()).unwrap_or(Path::new("."));
            let parent=fs::canonicalize(parent)?;
            if parent.starts_with(fs::canonicalize(root)?){return Err(err("export outside library"));}
            let mut tmp=tempfile::NamedTempFile::new_in(parent)?;
            tmp.write_all(&data)?;tmp.as_file().sync_all()?;tmp.persist_noclobber(path).map_err(|e|e.error)?;
        },
        [_,cmd,file] if cmd=="inspect-signed-text"=>{
            let mut data=Vec::new();fs::File::open(file)?.take(nexus::knowledge::MAX_CAPSULE as u64+1).read_to_end(&mut data)?;
            json(&nexus::knowledge::inspect_capsule(&data).ok_or_else(||err("invalid signed text capsule"))?)?;
        },
        [_,cmd,cert] if cmd=="certificate-fingerprint"=>{
            let digest=nexus::secure_network::certificate_digest(Path::new(cert))?;
            println!("{}",digest.iter().map(|x|format!("{x:02x}")).collect::<Vec<_>>().join(""));
        },
        [_,cmd,db,root,ip,ca,cert,key,heads @ ..] if cmd=="serve-known-peers"=>{
            let source=history(root)?;
            nexus::peers::ensure_outside(Path::new(db),&[Path::new(root)])?;
            nexus::secure_network::serve_selection_managed(TcpListener::bind(addr(ip)?)?,&source,heads,Path::new(ca),Path::new(cert),Path::new(key),Path::new(db))?;
        },
        [_,cmd,db,id,pin,label,name] if cmd=="peer-approve"=>nexus::peers::approve(Path::new(db),id,pin,label,name)?,
        [_,cmd,db] if cmd=="peer-list"=>json(&nexus::peers::list(Path::new(db))?)?,
        [_,cmd,db,id] if cmd=="peer-revoke"=>nexus::peers::revoke(Path::new(db),id)?,
        [_,cmd,db,id,cache,root,ip,ca,cert,key,attempts] if cmd=="pull-known-peer"=>{
            let attempts=attempts.parse::<usize>().map_err(|_|err("expected attempt count 1–5"))?;
            if !(1..=5).contains(&attempts){return Err(err("expected attempt count 1–5"));}
            let peer=nexus::peers::approved(Path::new(db),id)?;
            let endpoint=nexus::peers::endpoint(ip)?;
            let (stage,dest)=separate_histories(cache,root)?;
            nexus::peers::ensure_outside(Path::new(db),&[Path::new(cache),Path::new(root)])?;
            let report=nexus::secure_network::pull_selection_pinned(endpoint.into(),&peer.hostname,&dest,&stage,Path::new(ca),Path::new(cert),Path::new(key),attempts,&peer.certificate)?;
            println!("Imported {} revisions",report.imported);json(&report)?;
        },
        [_,cmd,bind,port,identity,cert] if cmd=="announce-peer"=>{
            let port=port.parse::<u16>().map_err(|_|err("invalid TLS port"))?;
            let key=nexus::keyvault::load_interactive(Path::new(identity))?;
            let digest=nexus::secure_network::certificate_digest(Path::new(cert))?;
            eprintln!("Identity fingerprint: {}",nexus::identity::fingerprint(&key.verifying_key().to_bytes()));
            eprintln!("TLS certificate fingerprint: {}",digest.iter().map(|x|format!("{x:02x}")).collect::<Vec<_>>().join(""));
            nexus::discovery::serve(std::net::UdpSocket::bind(addr(bind)?)?,port,digest,&key)?;
        },
        [_,cmd,target,seconds] if cmd=="discover-peers"=>{
            let target=target.parse::<std::net::SocketAddrV4>().map_err(|_|err("expected IPv4:port"))?;
            let seconds=seconds.parse::<u64>().map_err(|_|err("expected seconds 1–5"))?;
            json(&nexus::discovery::scan(target,seconds)?)?;
        },
        [_,cmd,root,id,quote] if cmd=="quote-evidence"=>json(&nexus::claims::verify_quote(&history(root)?,id,quote,&nexus::trust::TrustStore::default())?)?,
        [_,cmd,root,ip,ca,cert,key,heads @ ..] if cmd=="serve-selection-tls"=>{
            let source=history(root)?;
            nexus::secure_network::serve_selection(TcpListener::bind(addr(ip)?)?,&source,heads,Path::new(ca),Path::new(cert),Path::new(key))?;
        },
        [_,cmd,cache,root,ip,name,ca,cert,key,attempts,pin] if cmd=="pull-paired-tls"=>{
            let attempts=attempts.parse::<usize>().map_err(|_|err("expected attempt count 1–5"))?;
            if !(1..=5).contains(&attempts){return Err(err("expected attempt count 1–5"));}
            let (stage,dest)=separate_histories(cache,root)?;
            let report=nexus::secure_network::pull_selection_pinned(addr(ip)?,name,&dest,&stage,Path::new(ca),Path::new(cert),Path::new(key),attempts,pin)?;
            println!("Imported {} revisions",report.imported);
            json(&report)?;
        },
        [_,cmd,cache,root,ip,name,ca,cert,key,attempts] if cmd=="retry-selection-tls"=>{
            let attempts=attempts.parse::<usize>().map_err(|_|err("expected attempt count 1–5"))?;
            if !(1..=5).contains(&attempts){return Err(err("expected attempt count 1–5"));}
            let (stage,dest)=separate_histories(cache,root)?;
            let report=nexus::secure_network::pull_selection_retry(addr(ip)?,name,&dest,&stage,Path::new(ca),Path::new(cert),Path::new(key),attempts)?;
            println!("Imported {} revisions",report.imported);
            json(&report)?;
        },
        [_,cmd,cache,root,ip,name,ca,cert,key] if cmd=="resume-selection-tls"=>{
            let (stage,dest)=separate_histories(cache,root)?;
            let report=nexus::secure_network::pull_selection_cached(addr(ip)?,name,&dest,&stage,Path::new(ca),Path::new(cert),Path::new(key))?;
            println!("Imported {} revisions",report.imported);
            json(&report)?;
        },
        [_,cmd,root,ip,name,ca,cert,key] if cmd=="pull-selection-tls"=>{
            let report=nexus::secure_network::pull_selection(addr(ip)?,name,&history(root)?,Path::new(ca),Path::new(cert),Path::new(key))?;
            println!("Imported {} revisions",report.imported);
            json(&report)?;
        },
        [_,cmd,file] if cmd=="preview-mobile"=>json(&nexus::mobile::preview(Path::new(file))?)?,
        [_,cmd,root,key,file] if cmd=="import-mobile"=>json(&nexus::mobile::import(&history(root)?,&nexus::keyvault::load_interactive(Path::new(key))?,Path::new(file))?)?,
        [_,cmd,root,file,ids @ ..] if cmd=="export-mobile"=>{
            println!("Exported {} unsigned drafts",nexus::mobile::export(&history(root)?,ids,Path::new(file))?);
        },
        [_,cmd,root,key,title,expr,expected,parents @ ..] if cmd=="publish-experiment"=>{
            let expected=expected.parse().map_err(|_|err("expected integer"))?;
            println!("{}",nexus::experiment::publish(&history(root)?,&nexus::keyvault::load_interactive(Path::new(key))?,title,expr,expected,parents.to_vec())?);
        },
        [_,cmd,root,id] if cmd=="reproduce"=>{
            let report=nexus::experiment::reproduce(&history(root)?,id)?;
            json(&report)?;
            if !report.matches{return Err(err("experiment mismatch"));}
        },
        [_,cmd,input,key] if cmd=="library-vault-attach-pipe"=>nexus::library_vault::attach_pipe(Path::new(input),Path::new(key))?,
        [_,cmd,input] if cmd=="library-vault-attachment-pipe"=>nexus::library_vault::attachment_pipe(Path::new(input))?,
        [_,cmd,input,key] if cmd=="library-vault-publish-pipe"=>nexus::library_vault::publish_pipe(Path::new(input),Path::new(key))?,
        [_,cmd,input] if cmd=="library-vault-query-pipe"=>nexus::library_vault::query_pipe(Path::new(input))?,
        [_,cmd,input,args @ ..] if matches!(cmd.as_str(),"library-vault-browse"|"library-vault-read"|"library-vault-search")=>{
            let action=cmd.strip_prefix("library-vault-").ok_or_else(||err("invalid vault command"))?;
            json(&nexus::library_vault::query_interactive(Path::new(input),action,args)?)?;
        },
        [_,cmd,source,heads @ ..] if cmd=="library-vault-plan"=>json(&nexus::library_vault::selection_plan_interactive(Path::new(source),heads)?)?,
        [_,cmd,source,out,pin,heads @ ..] if cmd=="library-vault-share"=>json(&nexus::library_vault::export_selection_interactive(Path::new(source),Path::new(out),pin,heads)?)?,
        [_,cmd,dest,source,policy,pin,heads @ ..] if cmd=="library-vault-merge-trusted"=>json(&nexus::library_vault::merge_selection_trusted_interactive(Path::new(dest),Path::new(source),Path::new(policy),pin,heads)?)?,
        [_,cmd,dest,source,pin,heads @ ..] if cmd=="library-vault-merge-selected"=>json(&nexus::library_vault::merge_selection_interactive(Path::new(dest),Path::new(source),pin,heads)?)?,
        [_,cmd,vault,key,input,title,parents @ ..] if cmd=="library-vault-attach"=>json(&nexus::library_vault::attachment_interactive(Path::new(vault),Path::new(key),Path::new(input),title,parents.to_vec())?)?,
        [_,cmd,vault,id,out] if cmd=="library-vault-extract"=>{
            let password=zeroize::Zeroizing::new(rpassword::prompt_password("Library vault passphrase: ")?);
            json(&serde_json::json!({"bytes":nexus::library_vault::extract_attachment(Path::new(vault),password.as_bytes(),id,Path::new(out))?}))?;
        },
        [_,cmd,dest,source] if cmd=="library-vault-merge"=>json(&nexus::library_vault::merge_interactive(Path::new(dest),Path::new(source))?)?,
        [_,cmd,vault,out] if cmd=="library-vault-checkpoint"=>json(&nexus::library_vault::checkpoint_interactive(Path::new(vault),Path::new(out))?)?,
        [_,cmd,source,out,pin] if cmd=="library-vault-recover"=>json(&nexus::library_vault::recover_interactive(Path::new(source),Path::new(out),pin)?)?,
        [_,cmd,current,reference,pin] if cmd=="library-vault-continuity"=>{
            let report=nexus::library_vault::continuity_interactive(Path::new(current),Path::new(reference),pin)?;
            json(&report)?;
            if !report.preserves_reference{return Err(err("reference history is not fully preserved"));}
        },
        [_,cmd,vault,out] if cmd=="library-vault-rekey"=>json(&nexus::library_vault::rekey_interactive(Path::new(vault),Path::new(out))?)?,
        [_,cmd,vault,key,input] if cmd=="library-vault-publish"=>json(&nexus::library_vault::publish_interactive(Path::new(vault),Path::new(key),Path::new(input))?)?,
        [_,cmd,root,out] if cmd=="library-vault-create"=>json(&nexus::library_vault::interactive("create",Path::new(root),Some(Path::new(out)))?)?,
        [_,cmd,input] if cmd=="library-vault-verify"=>json(&nexus::library_vault::interactive("verify",Path::new(input),None)?)?,
        [_,cmd,input,out] if cmd=="library-vault-restore"=>json(&nexus::library_vault::interactive("restore",Path::new(input),Some(Path::new(out)))?)?,
        [_,cmd] if cmd=="seal-workspace-pipe"=>nexus::backup::pipe(true)?,
        [_,cmd] if cmd=="open-workspace-pipe"=>nexus::backup::pipe(false)?,
        [_,cmd,input,output] if cmd=="encrypt-backup"=>nexus::backup::interactive(Path::new(input),Path::new(output),true)?,
        [_,cmd,input,output] if cmd=="decrypt-backup"=>nexus::backup::interactive(Path::new(input),Path::new(output),false)?,
        [_,cmd,root,file] if cmd=="add-large"=>println!("{}",nexus::chunks::store_file(Path::new(root),Path::new(file))?),
        [_,cmd,root,id,file] if cmd=="extract-large"=>nexus::chunks::extract(Path::new(root),id,Path::new(file))?,
        [_,cmd,staging,dst,objects,revisions,name,ca,cert,key] if cmd=="pull-library-tls"=>{
            let (stage,dest)=separate_histories(staging,dst)?;
            let ca=Path::new(ca); let cert=Path::new(cert); let key=Path::new(key);
            nexus::secure_network::pull(addr(objects)?,name,&stage.objects,ca,cert,key)?;
            nexus::secure_network::pull(addr(revisions)?,name,&stage.revisions,ca,cert,key)?;
            println!("Imported {} revisions",dest.import(&stage)?);
        },
        [_,cmd,root,file] if cmd=="add"=>println!("{}",nexus::put(Path::new(root),&read_file(file)?)?),
        [_,cmd,root] if cmd=="list"=>{for id in nexus::list(Path::new(root))?{println!("{id}");}},
        [_,cmd,src,dst] if cmd=="sync"=>println!("Copied {} objects",nexus::sync(Path::new(src),Path::new(dst))?),
        [_,cmd,key] if cmd=="keygen-protected"=>println!("{}",identity::fingerprint(&nexus::keyvault::generate_protected(Path::new(key))?)),
        [_,cmd,key] if cmd=="keygen"=>println!("{}",identity::fingerprint(&identity::generate(Path::new(key))?)),
        [_,cmd,root,key,title,file,parents @ ..] if cmd=="publish-attachment"=>{
            println!("{}",nexus::attachments::publish(&history(root)?,&nexus::keyvault::load_interactive(Path::new(key))?,title.clone(),Path::new(file),parents.to_vec())?);
        },
        [_,cmd,root,id,file] if cmd=="extract-attachment"=>nexus::attachments::extract(&history(root)?,id,Path::new(file))?,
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
            let signed=SignedRevision::sign(Revision{title:title.clone(),object,parents,sources},&nexus::keyvault::load_interactive(Path::new(key))?);
            println!("{}",h.append(&signed)?);
        },
        [_,cmd,root,key,title,file,parents @ ..] if cmd=="meta-publish"=>{
            let patch: nexus::collaboration::Patch=serde_json::from_slice(&read_file(file)?).map_err(io::Error::other)?;
            println!("{}",nexus::collaboration::publish(&history(root)?,&nexus::keyvault::load_interactive(Path::new(key))?,title.clone(),parents.to_vec(),patch)?);
        },
        [_,cmd,root,heads @ ..] if cmd=="meta-view"&&!heads.is_empty()=>json(&nexus::collaboration::materialize(&history(root)?,heads)?)?,
        [_,cmd,root] if cmd=="audit"=>{
            let report=nexus::audit::inspect(&history(root)?)?;
            json(&report)?;
            if !report.issues.is_empty(){return Err(err("audit detected problems"));}
        },
        [_,cmd,root,index] if cmd=="index"=>println!("Indexed {} revisions",nexus::catalog::rebuild(&history(root)?,Path::new(index))?),
        [_,cmd,index,query] if cmd=="search-index"=>json(&nexus::catalog::search(Path::new(index),query,20)?)?,
        [_,cmd,root,id,quote,policy] if cmd=="verify-quote"=>json(&nexus::claims::verify_quote(&history(root)?,id,quote,&nexus::trust::TrustStore::load(Path::new(policy))?)?)?,
        [_,cmd,root,offset,limit] if cmd=="browse"=>json(&nexus::library::browse(&history(root)?,offset.parse().map_err(|_|err("invalid offset"))?,limit.parse().map_err(|_|err("invalid limit"))?)?)?,
        [_,cmd] if cmd=="version"=>println!("{}",env!("CARGO_PKG_VERSION")),
        [_,cmd,root,id] if cmd=="trace"=>json(&nexus::graph::trace(&history(root)?,id)?)?,
        [_,cmd,root,id] if cmd=="read-document"=>json(&nexus::reader::read(&history(root)?,id)?)?,
        [_,cmd,root,id] if cmd=="inspect"=>json(&history(root)?.read(id)?)?,
        [_,cmd,root] if cmd=="heads"=>json(&history(root)?.heads()?)?,
        [_,cmd,root,query] if cmd=="search-vector"=>json(&nexus::vector::search(&history(root)?,query,20)?)?,
        [_,cmd,root,query] if cmd=="search"=>json(&search::search(&history(root)?,query,20)?)?,
        [_,cmd,src,dst,heads @ ..] if cmd=="plan-exchange"=>{
            let (source,dest)=separate_histories(src,dst)?;
            json(&nexus::exchange::plan(&source,&dest,heads)?)?;
        },
        [_,cmd,src,dst,heads @ ..] if cmd=="exchange"=>{
            let (source,dest)=separate_histories(src,dst)?;
            println!("Imported {} revisions",nexus::exchange::transfer(&source,&dest,heads)?);
        },
        [_,cmd,src,dst] if cmd=="sync-history"=>println!("Imported {} revisions",history(dst)?.import(&history(src)?)?),
        [_,cmd,path,id,status] if cmd=="trust"=>{
            let status=match status.as_str(){"trusted"=>nexus::trust::Status::Trusted,"blocked"=>nexus::trust::Status::Blocked,"unknown"=>nexus::trust::Status::Unknown,_=>return Err(err("invalid trust status"))};
            let path=Path::new(path);
            let mut policy=nexus::trust::TrustStore::load(path)?;
            policy.set(id,status)?;
            policy.save(path)?;
        },
        [_,cmd,root,id,policy] if cmd=="assess"=>json(&nexus::evidence::assess(&history(root)?,id,&nexus::trust::TrustStore::load(Path::new(policy))?)?)?,
        [_,cmd,file,expected] if cmd=="verify-wasm"=>{
            let actual=nexus::sandbox::run(&read_file(file)?)?;
            let expected:i64=expected.parse().map_err(|_|err("expected integer"))?;
            json(&serde_json::json!({"actual":actual,"expected":expected,"matches":actual==expected}))?;
            if actual!=expected{return Err(err("verification mismatch"));}
        },
        [_,cmd,expr,expected] if cmd=="verify-arithmetic"=>{
            let report=nexus::verify::check(expr,expected.parse().map_err(|_|err("expected integer"))?)?;
            json(&report)?;
            if !report.matches{return Err(err("verification mismatch"));}
        },
        [_,cmd,staging,dst,objects,revisions] if cmd=="pull-library"=>{
            let (stage,dest)=separate_histories(staging,dst)?;
            network::pull(addr(objects)?,&stage.objects)?;
            network::pull(addr(revisions)?,&stage.revisions)?;
            println!("Imported {} revisions",dest.import(&stage)?);
        },
        [_,cmd,root,ip,ca,cert,key] if cmd=="serve-tls"=>{
            nexus::secure_network::serve(TcpListener::bind(addr(ip)?)?,Path::new(root),Path::new(ca),Path::new(cert),Path::new(key))?;
        },
        [_,cmd,root,ip,name,ca,cert,key] if cmd=="pull-tls"=>{
            println!("Copied {} objects",nexus::secure_network::pull(addr(ip)?,name,Path::new(root),Path::new(ca),Path::new(cert),Path::new(key))?);
        },
        [_,cmd,root,ip] if cmd=="serve-public"=>{
            eprintln!("WARNING: public unencrypted read-only store; never use private content.");
            network::serve(TcpListener::bind(addr(ip)?)?,Path::new(root))?;
        },
        [_,cmd,root,ip] if cmd=="pull"=>println!("Copied {} objects",network::pull(addr(ip)?,Path::new(root))?),
        _=>return Err(err("Usage: nexus sign-update KEY VERSION PLATFORM ARTIFACT OUT | check-update MANIFEST SIGNER CURRENT PLATFORM | verify-update-package MANIFEST SIGNER CURRENT PLATFORM ARTIFACT | export-signed-text LIB ID FILE | inspect-signed-text FILE | certificate-fingerprint TLS_CERT | serve-known-peers DB LIB IP:PORT CA CERT KEY REVISION... | peer-approve DB ID CERT_FINGERPRINT LABEL HOSTNAME | peer-list DB | peer-revoke DB ID | pull-known-peer DB ID CACHE LIB IPv4:PORT CA CERT KEY ATTEMPTS | pull-paired-tls CACHE LIB IP:PORT SERVER_NAME CA CERT KEY ATTEMPTS CERT_FINGERPRINT | announce-peer IP:UDP_PORT TLS_PORT IDENTITY_KEY TLS_CERT | discover-peers IPv4:UDP_PORT SECONDS | retry-selection-tls CACHE LIB IP:PORT SERVER_NAME CA CERT KEY ATTEMPTS | resume-selection-tls CACHE LIB IP:PORT SERVER_NAME CA CERT KEY | quote-evidence LIB REVISION QUOTE | serve-selection-tls LIB IP:PORT CA CERT KEY REVISION... | pull-selection-tls LIB IP:PORT SERVER_NAME CA CERT KEY | preview-mobile FILE | import-mobile LIB KEY FILE | export-mobile LIB FILE REVISION... | publish-experiment LIB KEY TITLE EXPR EXPECTED [PARENT ...] | reproduce LIB REVISION | plan-exchange SOURCE DEST REVISION... | exchange SOURCE DEST REVISION... | library-vault-create LIB OUT | library-vault-verify VAULT | library-vault-restore VAULT NEW_LIB | library-vault-browse VAULT OFFSET LIMIT | library-vault-read VAULT REVISION | library-vault-search VAULT LIMIT | library-vault-publish VAULT KEY INPUT_JSON | library-vault-attach VAULT KEY FILE TITLE [PARENT ...] | library-vault-extract VAULT REVISION OUT | library-vault-merge DEST SOURCE | library-vault-plan SOURCE REVISION... | library-vault-share SOURCE OUT APPROVAL REVISION... | library-vault-merge-selected DEST SOURCE APPROVAL REVISION... | library-vault-merge-trusted DEST SOURCE POLICY APPROVAL REVISION... | library-vault-rekey VAULT NEW_VAULT | library-vault-checkpoint VAULT NEW_CHECKPOINT | library-vault-recover CHECKPOINT NEW_VAULT PIN | library-vault-continuity CURRENT CHECKPOINT PIN | encrypt-backup INPUT OUTPUT | decrypt-backup INPUT OUTPUT | search-vector LIB QUERY | trace LIB REVISION | version | browse LIB OFFSET LIMIT | read-document LIB REVISION | publish-attachment LIB KEY TITLE FILE [PARENT ...] | extract-attachment LIB REVISION FILE | index LIB DB | search-index DB QUERY | verify-quote LIB REVISION QUOTE POLICY | meta-publish LIB KEY TITLE PATCH [PARENT ...] | meta-view LIB HEAD ... | audit LIB | add-large STORE FILE | extract-large STORE ID FILE | pull-library-tls STAGING DEST OBJECTS_ADDR REVISIONS_ADDR SERVER_NAME CA CERT KEY | add STORE FILE | list STORE | sync SOURCE DEST | keygen-protected KEY | keygen KEY | publish LIB KEY TITLE FILE [--parent ID] [--source URL] | inspect LIB ID | heads LIB | search LIB QUERY | sync-history SOURCE DEST | trust POLICY AUTHOR STATUS | assess LIB ID POLICY | verify-wasm FILE EXPECTED | verify-arithmetic EXPR EXPECTED | pull-library STAGING DEST OBJECTS_ADDR REVISIONS_ADDR | serve-tls STORE IP:PORT CA CERT KEY | pull-tls STORE IP:PORT SERVER_NAME CA CERT KEY | serve-public STORE IP:PORT | pull STORE IP:PORT")),
    }
    Ok(())
}
