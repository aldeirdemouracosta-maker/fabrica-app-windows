use fabrica::*;
use std::{
    fs,
    io::{Read, Write},
    net::TcpListener,
    path::Path,
};
#[test]
fn sse2_matches_reference() {
    for len in 0..130 {
        let mut a = vec![65; len + 1];
        assert!(!binary(&a[1..]));
        for n in 1..=len {
            a[n] = 0;
            assert!(binary(&a[1..]));
            a[n] = 65;
        }
    }
}
#[test]
fn review_conflict_rollback() {
    let d = tempfile::tempdir().unwrap();
    let r = d.path();
    let f = Path::new("ação.rs");
    fs::write(r.join(f), "").unwrap();
    replace(r, f, "", "olá").unwrap();
    assert!(replace(r, f, "", "errado").is_err());
    assert_eq!(read(r, f).unwrap(), "olá");
    replace(r, f, "olá", "").unwrap();
    assert_eq!(read(r, f).unwrap(), "");
    assert!(diff("a\n", "b\n").contains("-a\n+b"));
}
#[test]
fn scope() {
    let d = tempfile::tempdir().unwrap();
    let r = d.path();
    for f in [".env", "secret.txt", "credentials.json", "main.rs"] {
        fs::write(r.join(f), "a").unwrap()
    }
    assert_eq!(scan(r).unwrap(), vec![Path::new("main.rs")]);
    for f in [
        ".env",
        "../main.rs",
        "secret.txt",
        "C:/a",
        "credentials.json",
    ] {
        assert!(read(r, Path::new(f)).is_err())
    }
    fs::write(r.join("main.rs"), [0]).unwrap();
    assert!(read(r, Path::new("main.rs")).is_err());
}
#[cfg(unix)]
#[test]
fn links() {
    let d = tempfile::tempdir().unwrap();
    std::os::unix::fs::symlink("/etc/passwd", d.path().join("link")).unwrap();
    assert!(read(d.path(), Path::new("link")).is_err());
}
fn mock(msg: &str) -> u16 {
    let srv = TcpListener::bind("127.0.0.1:0").unwrap();
    let port = srv.local_addr().unwrap().port();
    let body = serde_json::json!({"choices":[{"message":{"content":msg}}]}).to_string();
    std::thread::spawn(move || {
        for (path, data) in [
            ("GET /v1/models", r#"{"data":[{"id":"local"}]}"#),
            ("POST /v1/chat/completions", body.as_str()),
        ] {
            let (mut s, _) = srv.accept().unwrap();
            let mut buf = [0; 8192];
            let mut n = 0;
            loop {
                s.read_exact(&mut buf[n..n + 1]).unwrap();
                n += 1;
                if buf[..n].ends_with(b"\r\n\r\n") {
                    break;
                }
            }
            assert!(buf[..n].starts_with(path.as_bytes()));
            let len = std::str::from_utf8(&buf[..n])
                .unwrap()
                .lines()
                .find_map(|l| {
                    l.to_lowercase()
                        .strip_prefix("content-length:")
                        .map(|v| v.trim().parse::<usize>().unwrap())
                })
                .unwrap_or(0);
            s.read_exact(&mut buf[..len]).unwrap();
            write!(
                s,
                "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                data.len(),
                data
            )
            .unwrap();
        }
    });
    port
}
#[test]
fn local_ai() {
    assert_eq!(
        ask(mock(r#"{"content":"novo"}"#), "auto", "corrija", "a", true).unwrap(),
        "novo"
    );
}
#[test]
fn invalid_proposal() {
    assert!(ask(
        mock(r#"{"content":"b","path":"other"}"#),
        "auto",
        "corrija",
        "a",
        true
    )
    .is_err());
}
#[test]
fn chat() {
    assert_eq!(
        ask(mock("resposta"), "auto", "oi", "", false).unwrap(),
        "resposta"
    );
}
