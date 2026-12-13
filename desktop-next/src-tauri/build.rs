fn main() {
    println!("cargo:rerun-if-changed=icons/icon.ico");
    println!("cargo:rerun-if-changed=icons/icon.png");
    println!("cargo:rerun-if-changed=icons/32x32.png");
    println!("cargo:rerun-if-changed=icons/128x128.png");
    println!("cargo:rerun-if-changed=update-repository.txt");
    let repository = include_str!("update-repository.txt").trim();
    let valid = |part: &str| !part.is_empty() && part != "." && part != ".."
        && part.bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.'));
    assert!(repository.split_once('/').is_some_and(|(owner, name)| valid(owner) && valid(name)),
        "Invalid build-time GitHub repository (expected owner/name)");
    println!("cargo:rustc-env=MEDIASIST_UPDATE_REPOSITORY={repository}");
    tauri_build::build()
}
