use std::{env, fs, io, path::Path};
fn main() -> io::Result<()> {
    let args: Vec<String> = env::args().collect();
    match args.as_slice() {
        [_, cmd, root, file] if cmd == "add" => println!("{}", nexus::put(Path::new(root), &fs::read(file)?)?),
        [_, cmd, root] if cmd == "list" => {
            for id in nexus::list(Path::new(root))? { println!("{id}"); }
        }
        [_, cmd, source, dest] if cmd == "sync" => println!("Copied {} objects", nexus::sync(Path::new(source), Path::new(dest))?),
        _ => return Err(io::Error::new(io::ErrorKind::InvalidInput, "Usage: nexus add STORE FILE | list STORE | sync SOURCE DEST")),
    }
    Ok(())
}
