package main

import (
	"bufio"
	"io"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"testing"
	"time"
)

func TestPackagedLauncher(t *testing.T) {
	name := "Design-Forge-linux"
	if runtime.GOOS == "windows" {
		name = "Design-Forge-windows.exe"
	}
	if _, err := os.Stat(name); err != nil {
		name = filepath.Join("..", "dist", name)
	}
	path, err := filepath.Abs(name)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(path); err != nil {
		t.Fatal("Executável não encontrado. Compile primeiro ou extraia todo o ZIP.")
	}
	t.Setenv("FORGE_HOME", t.TempDir())
	t.Setenv("FORGE_HEADLESS", "1")
	cmd := exec.Command(path)
	out, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err = cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { cmd.Process.Kill(); cmd.Wait() }()
	sc := bufio.NewScanner(out)
	if !sc.Scan() || !sc.Scan() {
		t.Fatal("Iniciador não abriu")
	}
	u, err := url.Parse(sc.Text())
	if err != nil || u.Hostname() != "127.0.0.1" || len(u.Fragment) != 64 {
		t.Fatal("Sessão inesperada")
	}
	token := u.Fragment
	u.Fragment = ""
	client := http.Client{Timeout: 10 * time.Second}
	r, err := client.Get(u.String())
	if err != nil {
		t.Fatal("Sem resposta local")
	}
	raw, err := io.ReadAll(r.Body)
	r.Body.Close()
	if err != nil || r.StatusCode != 200 || string(raw) != page {
		t.Fatal("HTML diferente do pacote")
	}
	req, err := http.NewRequest("POST", u.String()+"shelf?op=read&slot=0", nil)
	if err != nil {
		t.Fatal(err)
	}
	req.Header.Set("Origin", u.Scheme+"://"+u.Host)
	req.Header.Set("X-Forge", token)
	r, err = client.Do(req)
	if err != nil {
		t.Fatal("Sem resposta do acervo")
	}
	defer r.Body.Close()
	raw, err = io.ReadAll(r.Body)
	if err != nil || string(raw) != "null" || r.StatusCode != 200 {
		t.Fatal("Falha no acervo isolado")
	}
	t.Log("Página e acervo do executável conferidos em " + runtime.GOOS + "/" + runtime.GOARCH)
}
