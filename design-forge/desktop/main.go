package main

import (
	"bytes"
	"crypto/rand"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"runtime"
	"strings"
	"time"
)

//go:embed studio.html
var page string

type Request struct {
	Base, Key, Action, ID, Filename, Subfolder, Type string
	Payload                                          json.RawMessage
}

func local(u *url.URL) bool {
	h := u.Hostname()
	return h == "localhost" || h == "127.0.0.1" || h == "::1"
}
func target(x Request) (string, string, error) {
	u, e := url.Parse(x.Base)
	if e != nil || u.User != nil || u.Hostname() == "" || u.RawQuery != "" || u.Fragment != "" || u.Opaque != "" || !(u.Scheme == "https" || u.Scheme == "http" && local(u)) {
		return "", "", fmt.Errorf("Endereço inválido. Use HTTPS ou um servidor local.")
	}
	m := "POST"
	u.Path = strings.TrimRight(u.Path, "/")
	switch x.Action {
	case "models":
		m = "GET"
		u.Path += "/models"
	case "chat":
		u.Path += "/chat/completions"
	case "image":
		u.Path += "/images/generations"
	case "queue", "history", "view":
		if !local(u) {
			return "", "", fmt.Errorf("ComfyUI deve estar no computador local")
		}
		switch x.Action {
		case "queue":
			u.Path += "/prompt"
		case "history":
			if strings.ContainsAny(x.ID, "/.") || x.ID == "" {
				return "", "", fmt.Errorf("ID inválido")
			}
			m = "GET"
			u.Path += "/history/" + x.ID
		case "view":
			m = "GET"
			u.Path += "/view"
			u.RawQuery = url.Values{"filename": {x.Filename}, "subfolder": {x.Subfolder}, "type": {"output"}}.Encode()
		}
	default:
		return "", "", fmt.Errorf("Operação inválida")
	}
	return u.String(), m, nil
}
func app(origin, token string) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
		if r.Host != strings.TrimPrefix(origin, "http://") {
			http.Error(w, "Host inválido", 403)
			return
		}
		if r.URL.Path == "/" && r.Method == "GET" {
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			io.WriteString(w, page)
			return
		}
		if r.Method != "POST" || r.Header.Get("X-Forge") != token || r.Header.Get("Origin") != origin || (r.URL.Path != "/api" && r.URL.Path != "/shelf") {
			http.Error(w, "Sessão inválida", 403)
			return
		}
		if r.URL.Path == "/shelf" {
			shelf(w, r)
			return
		}
		var x Request
		if json.NewDecoder(http.MaxBytesReader(w, r.Body, 8<<20)).Decode(&x) != nil {
			http.Error(w, "Pedido inválido", 400)
			return
		}
		dest, m, e := target(x)
		if e != nil {
			http.Error(w, e.Error(), 400)
			return
		}
		req, e := http.NewRequestWithContext(r.Context(), m, dest, bytes.NewReader(x.Payload))
		if e != nil {
			http.Error(w, "Verifique o endereço", 400)
			return
		}
		req.Header.Set("Content-Type", "application/json")
		if x.Key != "" {
			req.Header.Set("Authorization", "Bearer "+x.Key)
		}
		client := http.Client{Timeout: 240 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
		res, e := client.Do(req)
		if e != nil {
			http.Error(w, "Servidor indisponível. Confira endereço, porta e modelo.", 502)
			return
		}
		defer res.Body.Close()
		if res.StatusCode < 200 || res.StatusCode >= 300 {
			http.Error(w, fmt.Sprintf("Provedor retornou HTTP %d. Confira credencial, modelo e formato.", res.StatusCode), 502)
			return
		}
		if x.Action == "view" {
			w.Header().Set("Content-Type", "application/octet-stream")
		} else {
			w.Header().Set("Content-Type", "application/json")
		}
		io.Copy(w, io.LimitReader(res.Body, 32<<20))
	})
}
func main() {
	l, e := net.Listen("tcp4", "127.0.0.1:0")
	if e != nil {
		panic(e)
	}
	b := make([]byte, 32)
	if _, e = rand.Read(b); e != nil {
		panic(e)
	}
	token := hex.EncodeToString(b)
	origin := "http://" + l.Addr().String()
	link := origin + "/#" + token
	fmt.Println("LVCP Design Forge Ultimate • Mantenha esta janela aberta. Ctrl+C encerra a sessão.\n" + link)
	if os.Getenv("FORGE_HEADLESS") == "" {
		if runtime.GOOS == "windows" {
			exec.Command("rundll32", "url.dll,FileProtocolHandler", link).Start()
		} else {
			exec.Command("xdg-open", link).Start()
		}
	}
	s := http.Server{Handler: app(origin, token), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 30 * time.Second, IdleTimeout: 60 * time.Second}
	if err := s.Serve(l); err != nil {
		fmt.Println(err)
	}
}
