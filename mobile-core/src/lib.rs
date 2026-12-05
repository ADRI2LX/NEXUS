//! Narrow C/JNI boundary around the shared calculation kernel.
use nexus_compute::{evaluate,MAX_EXPRESSION_BYTES};
/// 0 = success, 1 = invalid expression, 2 = invalid argument or bridge error.
/// # Safety
/// input must point to len initialized readable bytes; output must be aligned,
/// writable and not overlap the input. Callers must guarantee these conditions.
#[no_mangle]
pub unsafe extern "C" fn nexus_compute_evaluate(input:*const u8,len:usize,output:*mut i64)->i32{
    if input.is_null()||output.is_null()||len==0||len>MAX_EXPRESSION_BYTES{return 2;}
    let result=std::panic::catch_unwind(||{
        let bytes=unsafe{std::slice::from_raw_parts(input,len)};
        std::str::from_utf8(bytes).ok().and_then(|s|evaluate(s).ok())
    });
    match result{Ok(Some(v))=>{unsafe{output.write(v)};0},Ok(None)=>1,Err(_)=>2}
}
const MAX_SCAN_OUTPUT:usize=32768;
const LIBRARY_IO:usize=4*1024*1024;
static LIBRARY_LOCK:std::sync::Mutex<()>=std::sync::Mutex::new(());
fn library_json(input:&[u8])->Option<Vec<u8>>{
    if input.len()>LIBRARY_IO{return None;}
    let r:serde_json::Value=serde_json::from_slice(input).ok()?;
    if r["action"]=="scientific"{return serde_json::to_vec(&serde_json::json!({"result":nexus_compute::science::evaluate(r["capsule"].as_str()?).ok()?})).ok();}
    let _guard=LIBRARY_LOCK.try_lock().ok()?;
    let base=std::path::Path::new(r["root"].as_str()?);
    if !base.is_absolute(){return None;}
    let store=nexus_knowledge::store::Store::open(&base.join("signed-library")).ok()?;
    store.migrate(&base.join("signed-text.json")).ok()?;
    let result=match r["action"].as_str()?{
        "author-export"=>serde_json::to_value(nexus_knowledge::author::export_identity(&base.join("author-key.enc"),r["client_pin"].as_str()?.as_bytes()).ok()?).ok()?,
        "author-restore"=>serde_json::json!({"fingerprint":nexus_knowledge::author::restore_identity(&base.join("author-key.enc"),r["capsule"].as_str()?.as_bytes(),r["client_pin"].as_str()?.as_bytes(),r["id"].as_str()?).ok()?}),
        "author-create"=>serde_json::json!({"fingerprint":nexus_knowledge::author::create(&base.join("author-key.enc"),r["client_pin"].as_str()?.as_bytes()).ok()?}),
        "author-inspect"=>serde_json::json!({"fingerprint":nexus_knowledge::author::fingerprint(&base.join("author-key.enc"),r["client_pin"].as_str()?.as_bytes()).ok()?}),
        "author-publish"=>{
            let p:serde_json::Value=serde_json::from_str(r["capsule"].as_str()?).ok()?;
            let id=nexus_knowledge::author::publish(&store,&base.join("author-key.enc"),r["client_pin"].as_str()?.as_bytes(),p["title"].as_str()?,p["text"].as_str()?,p["parent"].as_str().filter(|s|!s.is_empty())).ok()?;
            serde_json::json!({"id":id})
        },
        "learn-evaluate"=>serde_json::to_value(nexus_knowledge::learning::evaluate(&store,r["capsule"].as_str()?.as_bytes()).ok()?).ok()?,
        "evidence"=>serde_json::to_value(store.evidence(r["capsule"].as_str()?).ok()?).ok()?,
        "search-vector"=>serde_json::to_value(store.search_vector(r["capsule"].as_str()?).ok()?).ok()?,
        "export-branch"=>return store.export_branch(r["id"].as_str()?).ok(),
        "search"=>serde_json::to_value(store.search(r["capsule"].as_str()?).ok()?).ok()?,
        "ancestry"=>serde_json::to_value(store.ancestry(r["id"].as_str()?).ok()?).ok()?,
        "list"=>serde_json::to_value(store.list().ok()?).ok()?,
        "read"=>serde_json::to_value(store.read(r["id"].as_str()?).ok()?).ok()?,
        "import"=>serde_json::json!({"id":store.import(r["capsule"].as_str()?.as_bytes()).ok()?}),
        "serve-bundle"|"serve-branch"=>{
            let p=nexus_knowledge::transfer::SenderProfile::parse(r["capsule"].as_str()?.as_bytes()).ok()?;
            let selection=r["id"].as_str()?;
            let pin=r["client_pin"].as_str()?;
            let data=if r["action"]=="serve-branch"{store.export_branch(selection).ok()?}else{store.export_bundle(if selection.is_empty(){None}else{Some(selection)}).ok()?};
            let count=nexus_knowledge::bundle::Bundle::parse(&data).ok()?.capsules.len();
            let confirmed=nexus_knowledge::transfer::serve_profile_report(&p,&data,pin).ok()?;
            serde_json::json!({"documents":count,"sent":true,"receiver_save_reported":confirmed})
        },
        "receive-bundle"=>{
            let p=nexus_knowledge::transfer::Profile::parse(r["capsule"].as_str()?.as_bytes()).ok()?;
            let (report,ack)=nexus_knowledge::transfer::receive_saved(&p,r["id"].as_str()?,|data|store.import_bundle(data)).ok()?;
            serde_json::json!({"documents":report.documents,"missing_parents":report.missing_parents,"ancestry_complete":report.ancestry_complete,"receipt_sent":ack})
        },
        "import-bundle"=>serde_json::to_value(store.import_bundle(r["capsule"].as_str()?.as_bytes()).ok()?).ok()?,
        "encrypt-bundle"=>{
            let plain=store.export_bundle(r["id"].as_str().filter(|s|!s.is_empty())).ok()?;
            let encrypted=nexus_knowledge::backup::seal(&plain,r["client_pin"].as_str()?.as_bytes()).ok()?;
            let hex:String=encrypted.iter().map(|b|format!("{b:02x}")).collect();
            serde_json::json!({"format":"nexus-encrypted-bundle-v1","hex":hex})
        },
        "restore-encrypted"=>{
            let envelope:serde_json::Value=serde_json::from_str(r["capsule"].as_str()?).ok()?;
            if envelope["format"]!="nexus-encrypted-bundle-v1"{return None;}
            let hex=envelope["hex"].as_str()?.as_bytes();
            if hex.len()%2!=0||hex.len()>2*(nexus_knowledge::bundle::MAX_BUNDLE+64){return None;}
            let encrypted=hex.chunks_exact(2).map(|b|u8::from_str_radix(std::str::from_utf8(b).ok()?,16).ok()).collect::<Option<Vec<_>>>()?;
            let plain=nexus_knowledge::backup::open(&encrypted,r["client_pin"].as_str()?.as_bytes()).ok()?;
            serde_json::to_value(store.import_bundle(&plain).ok()?).ok()?
        },
        "export-bundle"=>return store.export_bundle(r["id"].as_str().filter(|s|!s.is_empty())).ok(),
        _=>return None
    };
    let data=serde_json::to_vec(&result).ok()?;
    (data.len()<=LIBRARY_IO).then_some(data)
}
/// # Safety
/// Input and output buffers must be valid and disjoint. Trusted native caller supplies private root.
#[no_mangle]
pub unsafe extern "C" fn nexus_signed_library(input:*const u8,len:usize,output:*mut u8,capacity:usize)->i32{
    if input.is_null()||output.is_null()||len==0||len>LIBRARY_IO||capacity>LIBRARY_IO{return -1;}
    match std::panic::catch_unwind(||library_json(unsafe{std::slice::from_raw_parts(input,len)})){
        Ok(Some(data)) if data.len()<=capacity=>{unsafe{std::ptr::copy_nonoverlapping(data.as_ptr(),output,data.len())};data.len() as i32},
        _=>-1
    }
}
fn update_json(input:&[u8])->Option<Vec<u8>>{
    if input.len()>32768{return None;}
    let r:serde_json::Value=serde_json::from_slice(input).ok()?;
    let manifest=r["manifest"].as_str()?.as_bytes();let pin=r["signer"].as_str()?;let current=r["current"].as_str()?;let platform=r["platform"].as_str()?;
    let result=match r.get("package_path"){
        Some(path)=>{let path=std::path::Path::new(path.as_str()?);if !path.is_absolute(){return None;}nexus_knowledge::update::verify_file(manifest,pin,current,platform,path)?},
        None=>nexus_knowledge::update::check(manifest,pin,current,platform)?
    };
    serde_json::to_vec(&result).ok()
}
/// # Safety
/// Input/output must be valid and disjoint.
#[no_mangle]
pub unsafe extern "C" fn nexus_check_update(input:*const u8,len:usize,output:*mut u8,capacity:usize)->i32{
    if input.is_null()||output.is_null()||len==0||len>32768||capacity>32768{return -1;}
    match std::panic::catch_unwind(||update_json(unsafe{std::slice::from_raw_parts(input,len)})){
        Ok(Some(data)) if data.len()<=capacity=>{unsafe{std::ptr::copy_nonoverlapping(data.as_ptr(),output,data.len())};data.len() as i32},
        _=>-1
    }
}
fn capsule_json(input:&[u8])->Option<Vec<u8>>{
    let result=nexus_knowledge::inspect_capsule(input)?;
    let data=serde_json::to_vec(&result).ok()?;
    (data.len()<=nexus_knowledge::MAX_CAPSULE).then_some(data)
}
/// Verify a signed text capsule. Output is unchanged on error.
/// # Safety
/// input and output must be valid, initialized for input, and nonoverlapping.
#[no_mangle]
pub unsafe extern "C" fn nexus_inspect_capsule(input:*const u8,len:usize,output:*mut u8,capacity:usize)->i32{
    if input.is_null()||output.is_null()||len==0||len>nexus_knowledge::MAX_CAPSULE||capacity>nexus_knowledge::MAX_CAPSULE{return -1;}
    match std::panic::catch_unwind(||capsule_json(unsafe{std::slice::from_raw_parts(input,len)})){
        Ok(Some(data)) if data.len()<=capacity=>{unsafe{std::ptr::copy_nonoverlapping(data.as_ptr(),output,data.len())};data.len() as i32},
        _=>-1
    }
}
fn scan_json(input:&[u8])->Option<Vec<u8>>{
    if input.is_empty()||input.len()>64{return None;}
    let target=std::str::from_utf8(input).ok()?;
    let peers=nexus_discovery::scan_mobile(target).ok()?;
    let data=serde_json::to_vec(&peers).ok()?;
    (data.len()<=MAX_SCAN_OUTPUT).then_some(data)
}
/// Return output byte count, or -1 for invalid input, failed scan or insufficient space.
/// # Safety
/// The input and output must be valid for their indicated lengths and disjoint.
#[no_mangle]
pub unsafe extern "C" fn nexus_discover_peers(input:*const u8,len:usize,output:*mut u8,capacity:usize)->i32{
    if input.is_null()||output.is_null()||len==0||len>64||capacity==0||capacity>MAX_SCAN_OUTPUT{return -1;}
    let result=std::panic::catch_unwind(||scan_json(unsafe{std::slice::from_raw_parts(input,len)}));
    match result{
        Ok(Some(data)) if data.len()<=capacity=>{
            unsafe{std::ptr::copy_nonoverlapping(data.as_ptr(),output,data.len())};data.len() as i32
        },
        _=>-1
    }
}
#[cfg(target_os="android")]
mod android{
    use super::*;
    use jni::{JNIEnv,objects::{JClass,JByteArray},sys::{jlongArray,jbyteArray}};
    #[no_mangle]
    pub extern "system" fn Java_org_nexus_local_NativeCompute_libraryNative(env:JNIEnv,_class:JClass,bytes:JByteArray)->jbyteArray{
        let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||{
            let len=env.get_array_length(&bytes).ok()? as usize;
            if len==0||len>LIBRARY_IO{return None;}
            library_json(&env.convert_byte_array(&bytes).ok()?)
        })).ok().flatten();
        result.and_then(|data|env.byte_array_from_slice(&data).ok()).map(|a|a.into_raw()).unwrap_or(std::ptr::null_mut())
    }
    #[no_mangle]
    pub extern "system" fn Java_org_nexus_local_NativeCompute_updateNative(env:JNIEnv,_class:JClass,bytes:JByteArray)->jbyteArray{
        let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||{
            let len=env.get_array_length(&bytes).ok()? as usize;
            if len==0||len>32768{return None;}
            update_json(&env.convert_byte_array(&bytes).ok()?)
        })).ok().flatten();
        result.and_then(|data|env.byte_array_from_slice(&data).ok()).map(|a|a.into_raw()).unwrap_or(std::ptr::null_mut())
    }
    #[no_mangle]
    pub extern "system" fn Java_org_nexus_local_NativeCompute_inspectNative(env:JNIEnv,_class:JClass,bytes:JByteArray)->jbyteArray{
        let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||{
            let len=env.get_array_length(&bytes).ok()? as usize;
            if len==0||len>nexus_knowledge::MAX_CAPSULE{return None;}
            capsule_json(&env.convert_byte_array(&bytes).ok()?)
        })).ok().flatten();
        result.and_then(|data|env.byte_array_from_slice(&data).ok()).map(|a|a.into_raw()).unwrap_or(std::ptr::null_mut())
    }
    #[no_mangle]
    pub extern "system" fn Java_org_nexus_local_NativeCompute_discoverNative(env:JNIEnv,_class:JClass,bytes:JByteArray)->jbyteArray{
        let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||{
            let len=env.get_array_length(&bytes).ok()? as usize;
            if len==0||len>64{return None;}
            scan_json(&env.convert_byte_array(&bytes).ok()?)
        })).ok().flatten();
        result.and_then(|data|env.byte_array_from_slice(&data).ok()).map(|a|a.into_raw()).unwrap_or(std::ptr::null_mut())
    }
    #[no_mangle]
    pub extern "system" fn Java_org_nexus_local_NativeCompute_evaluateNative(env:JNIEnv,_class:JClass,bytes:JByteArray)->jlongArray{
        let result=std::panic::catch_unwind(std::panic::AssertUnwindSafe(||{
            let len=env.get_array_length(&bytes).ok()? as usize;
            if len==0||len>MAX_EXPRESSION_BYTES{return Some([2,0]);}
            let data=env.convert_byte_array(&bytes).ok()?;
            let mut value=0i64;
            let status=unsafe{nexus_compute_evaluate(data.as_ptr(),data.len(),&mut value)};
            Some([i64::from(status),value])
        })).ok().flatten().unwrap_or([2,0]);
        match env.new_long_array(2){
            Ok(array) if env.set_long_array_region(&array,0,&result).is_ok()=>array.into_raw(),
            _=>std::ptr::null_mut(),
        }
    }
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn signed_library_abi_migration_and_reopen(){
        use nexus_knowledge::{Capsule,Revision,SignedRevision};
        let dir=tempfile::tempdir().unwrap();
        let key=ed25519_dalek::SigningKey::from_bytes(&[17;32]);
        let make=|text:&str|{
            let signed=SignedRevision::sign(Revision{title:text.into(),object:blake3::hash(text.as_bytes()).to_hex().to_string(),parents:vec![],sources:vec![]},&key);
            let id=signed.id();
            let capsule=serde_json::to_string(&Capsule{format:"nexus-text-capsule-v1".into(),id:id.clone(),signed,text:text.into()}).unwrap();
            (id,capsule)
        };
        let (first,legacy)=make("Éducation");
        let (second,capsule)=make("Maji");
        std::fs::write(dir.path().join("signed-text.json"),legacy).unwrap();
        let call=|action:&str,id:&str,capsule:&str|->Option<serde_json::Value>{
            let req=serde_json::to_vec(&serde_json::json!({"root":dir.path().to_str().unwrap(),"action":action,"id":id,"capsule":capsule})).unwrap();
            let mut out=vec![0u8;LIBRARY_IO];
            let n=unsafe{nexus_signed_library(req.as_ptr(),req.len(),out.as_mut_ptr(),out.len())};
            if n<0{return None;}
            serde_json::from_slice(&out[..n as usize]).ok()
        };
        assert_eq!(call("list","","").unwrap().as_array().unwrap().len(),1);
        assert_eq!(call("read",&first,"").unwrap()["text"],"Éducation");
        assert_eq!(call("import","",&capsule).unwrap()["id"],second.as_str());
        assert_eq!(call("import","",&capsule).unwrap()["id"],second.as_str());
        assert_eq!(call("list","","").unwrap().as_array().unwrap().len(),2);
        let batch=call("export-bundle","","").unwrap();
        assert_eq!(batch["capsules"].as_array().unwrap().len(),2);
        let batch=serde_json::to_string(&batch).unwrap();
        assert_eq!(call("import-bundle","",&batch).unwrap()["documents"],2);
        let other=tempfile::tempdir().unwrap();
        let req=serde_json::to_vec(&serde_json::json!({"root":other.path().to_str().unwrap(),"action":"import-bundle","capsule":batch})).unwrap();
        let mut out=vec![0;LIBRARY_IO];
        assert!(unsafe{nexus_signed_library(req.as_ptr(),req.len(),out.as_mut_ptr(),out.len())}>0);
        assert_eq!(nexus_knowledge::store::Store::open(&other.path().join("signed-library")).unwrap().list().unwrap().len(),2);
        // Native ABI encrypted export and restoration into another private store.
        let pass="correct horse backup passphrase";
        let secure_call=|root:&std::path::Path,action:&str,capsule:&str,pass:&str|->Option<serde_json::Value>{
            let req=serde_json::to_vec(&serde_json::json!({"root":root.to_str().unwrap(),"action":action,"id":"","capsule":capsule,"client_pin":pass})).unwrap();
            let mut out=vec![0;LIBRARY_IO];
            let n=unsafe{nexus_signed_library(req.as_ptr(),req.len(),out.as_mut_ptr(),out.len())};
            if n<0{return None;}serde_json::from_slice(&out[..n as usize]).ok()
        };
        let encrypted=secure_call(dir.path(),"encrypt-bundle","",pass).unwrap();
        assert_eq!(encrypted["format"],"nexus-encrypted-bundle-v1");
        let encrypted=serde_json::to_string(&encrypted).unwrap();
        let backup_dest=tempfile::tempdir().unwrap();
        assert!(secure_call(backup_dest.path(),"restore-encrypted",&encrypted,"wrong passphrase").is_none());
        assert!(nexus_knowledge::store::Store::open(&backup_dest.path().join("signed-library")).unwrap().list().unwrap().is_empty());
        assert_eq!(secure_call(backup_dest.path(),"restore-encrypted",&encrypted,pass).unwrap()["documents"],2);
        assert_eq!(nexus_knowledge::store::Store::open(&backup_dest.path().join("signed-library")).unwrap().list().unwrap().len(),2);
        assert_eq!(call("search","","education").unwrap()[0]["id"],first.as_str());
        assert!(call("ancestry",&first,"").unwrap()["ancestry_complete"].as_bool().unwrap());
        assert!(call("import","","invalid").is_none());
        assert!(call("read","../secret","").is_none());
        std::fs::write(dir.path().join("signed-library").join(format!("{second}.json")),b"tampered").unwrap();
        assert!(call("read",&second,"").is_none());
        assert!(dir.path().join("signed-text.json").exists());
    }
    #[test]
    fn discovery_invalid_abi(){
        let mut out=[42u8;64];let target=b"8.8.8.8:45879";
        assert_eq!(unsafe{nexus_discover_peers(target.as_ptr(),target.len(),out.as_mut_ptr(),out.len())},-1);
        assert_eq!(out,[42u8;64]);
        assert_eq!(unsafe{nexus_discover_peers(std::ptr::null(),1,out.as_mut_ptr(),out.len())},-1);
    }
    #[test]
    fn abi_checks(){
        let mut v=99;
        let good=b"2 3 +";
        assert_eq!(unsafe{nexus_compute_evaluate(good.as_ptr(),good.len(),&mut v)},0);
        assert_eq!(v,5);
        let bad=b"1 0 /";
        assert_eq!(unsafe{nexus_compute_evaluate(bad.as_ptr(),bad.len(),&mut v)},1);
        assert_eq!(v,5);
        assert_eq!(unsafe{nexus_compute_evaluate(std::ptr::null(),1,&mut v)},2);
        assert_eq!(unsafe{nexus_compute_evaluate(good.as_ptr(),MAX_EXPRESSION_BYTES+1,&mut v)},2);
    }
}
