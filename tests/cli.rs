use std::{fs,process::Command};
#[test]
fn cli_publish_search_sync(){
    let tmp=tempfile::tempdir().unwrap();
    let key=tmp.path().join("key");
    let lib=tmp.path().join("lib");
    let dest=tmp.path().join("dest");
    let text=tmp.path().join("lesson.txt");
    fs::write(&text,"Water and science").unwrap();
    let run=|args:&[&str]|{
        let out=Command::new(env!("CARGO_BIN_EXE_nexus")).args(args).output().unwrap();
        assert!(out.status.success(),"{:?}: {}",args,String::from_utf8_lossy(&out.stderr));
        String::from_utf8(out.stdout).unwrap()
    };
    run(&["keygen",key.to_str().unwrap()]);
    let id=run(&["publish",lib.to_str().unwrap(),key.to_str().unwrap(),"Lesson",text.to_str().unwrap(),"--source","https://example.org"]);
    assert!(run(&["search",lib.to_str().unwrap(),"water"]).contains(id.trim()));
    assert!(run(&["sync-history",lib.to_str().unwrap(),dest.to_str().unwrap()]).contains("1 revisions"));
    assert!(run(&["sync-history",lib.to_str().unwrap(),dest.to_str().unwrap()]).contains("0 revisions"));
    assert!(run(&["inspect",dest.to_str().unwrap(),id.trim()]).contains("Lesson"));
}

#[test]
fn rejects_overlapping_staging_before_network_access(){
    let tmp=tempfile::tempdir().unwrap();
    let root=tmp.path().join("library");
    let out=Command::new(env!("CARGO_BIN_EXE_nexus"))
        .args(["pull-library",root.to_str().unwrap(),root.to_str().unwrap(),"127.0.0.1:1","127.0.0.1:1"])
        .output().unwrap();
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("separate"));
}
