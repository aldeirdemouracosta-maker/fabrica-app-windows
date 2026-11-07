// fabrica-web: a mesma tela do Fabrica.exe, aberta no navegador. Serve para o
// Linux sem janela gráfica (ou WSL) e para testar a tela inteira de verdade.
//
//	fabrica-web [-addr 127.0.0.1:8765] [pasta-do-projeto]
package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"log"
	"net/http"
	"reflect"
	"strings"
	"sync"
	"time"

	"fabrica/frontend"
	"fabrica/internal/api"
	"fabrica/internal/config"
	"fabrica/internal/engine"
)

// bridge.js faz a tela achar window.go.main.App e window.runtime.EventsOn,
// como dentro da janela Wails.
const bridgeJS = `(() => {
  const handlers = {};
  window.runtime = { EventsOn: (ev, fn) => { (handlers[ev] = handlers[ev] || []).push(fn); } };
  const call = (name, args) => fetch("/call/" + name, { method: "POST", body: JSON.stringify(args) })
    .then((r) => r.ok ? r.json() : r.text().then((t) => { throw new Error(t); }));
  window.go = { main: { App: new Proxy({}, { get: (_, name) => (...args) => {
    if (name === "PickZipPath") return Promise.resolve(window.prompt("Arquivo .zip (caminho completo):") || "");
    if (name === "PickAttachmentPath") return Promise.resolve(window.prompt("Arquivo para anexar (caminho completo):") || "");
    if (name === "OpenURL") { window.open(args[0], "_blank"); return Promise.resolve(null); }
    if (name === "ImportZip") {
      const p = window.prompt("Arquivo .zip (caminho completo):");
      return p ? call("OpenProject", [p]) : Promise.resolve("");
    }
    if (name === "PickProject") {
      const dir = window.prompt("Pasta do projeto (caminho completo):");
      return dir ? call("OpenProject", [dir]) : Promise.resolve("");
    }
    return call(name, args);
  } }) } };
  const es = new EventSource("/events");
  es.onmessage = (m) => {
    const { event, data } = JSON.parse(m.data);
    if (event === "__confirm") {
      const ok = window.confirm(data.title + "\n\n" + data.message);
      fetch("/answer/" + data.id, { method: "POST", body: ok ? "1" : "0" });
      return;
    }
    (handlers[event] || []).forEach((fn) => fn(data));
  };
})();`

type webUI struct {
	mu      sync.Mutex
	clients map[chan []byte]bool
	answers map[string]chan bool
	seq     int
}

func (u *webUI) broadcast(event string, data any) {
	b, err := json.Marshal(map[string]any{"event": event, "data": data})
	if err != nil {
		return
	}
	u.mu.Lock()
	defer u.mu.Unlock()
	for c := range u.clients {
		select {
		case c <- b:
		default: // cliente lento: descarta
		}
	}
}

func (u *webUI) Emit(event string, data any) { u.broadcast(event, data) }

// Confirm pergunta no navegador (window.confirm). Sem navegador aberto, recusa em 2 min.
func (u *webUI) Confirm(title, msg string) bool {
	u.mu.Lock()
	u.seq++
	id := fmt.Sprint(u.seq)
	ch := make(chan bool, 1)
	u.answers[id] = ch
	u.mu.Unlock()
	u.broadcast("__confirm", map[string]string{"id": id, "title": title, "message": msg})
	select {
	case ok := <-ch:
		return ok
	case <-time.After(2 * time.Minute):
		return false
	}
}

func main() {
	addr := flag.String("addr", "127.0.0.1:8765", "endereço (só local por padrão)")
	flag.Parse()
	ui := &webUI{clients: map[chan []byte]bool{}, answers: map[string]chan bool{}}
	e := engine.New(config.Dir(), ui)
	defer e.Close()
	a := &api.API{E: e}
	if dir := flag.Arg(0); dir != "" {
		if err := e.OpenProject(dir); err != nil {
			log.Fatal(err)
		}
	} else if p := e.Config().LastProject; p != "" {
		_ = e.OpenProject(p)
	}

	mux := http.NewServeMux()
	dist := frontend.Dist()
	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/" && r.URL.Path != "/index.html" {
			http.FileServerFS(dist).ServeHTTP(w, r)
			return
		}
		b, _ := fs.ReadFile(dist, "index.html")
		b = bytes.Replace(b, []byte(`<script src="app.js">`), []byte(`<script src="/bridge.js"></script><script src="app.js">`), 1)
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(b)
	})
	mux.HandleFunc("/bridge.js", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/javascript")
		io.WriteString(w, bridgeJS)
	})
	mux.HandleFunc("/events", func(w http.ResponseWriter, r *http.Request) {
		fl, ok := w.(http.Flusher)
		if !ok {
			http.Error(w, "sem streaming", 500)
			return
		}
		w.Header().Set("Content-Type", "text/event-stream")
		w.Header().Set("Cache-Control", "no-cache")
		ch := make(chan []byte, 256)
		ui.mu.Lock()
		ui.clients[ch] = true
		ui.mu.Unlock()
		defer func() { ui.mu.Lock(); delete(ui.clients, ch); ui.mu.Unlock() }()
		fl.Flush()
		for {
			select {
			case b := <-ch:
				fmt.Fprintf(w, "data: %s\n\n", b)
				fl.Flush()
			case <-r.Context().Done():
				return
			}
		}
	})
	mux.HandleFunc("/answer/", func(w http.ResponseWriter, r *http.Request) {
		id := strings.TrimPrefix(r.URL.Path, "/answer/")
		b, _ := io.ReadAll(r.Body)
		ui.mu.Lock()
		ch := ui.answers[id]
		delete(ui.answers, id)
		ui.mu.Unlock()
		if ch != nil {
			ch <- strings.TrimSpace(string(b)) == "1"
		}
	})
	mux.HandleFunc("/call/", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "use POST", http.StatusMethodNotAllowed)
			return
		}
		out, err := call(a, strings.TrimPrefix(r.URL.Path, "/call/"), r.Body)
		if err != nil {
			http.Error(w, err.Error(), http.StatusBadRequest)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(out)
	})
	log.Printf("Fábrica no navegador: http://%s", *addr)
	log.Fatal(http.ListenAndServe(*addr, mux))
}

// call executa um método de api.API pelo nome, com os argumentos em JSON.
func call(a *api.API, name string, body io.Reader) (any, error) {
	m := reflect.ValueOf(a).MethodByName(name)
	if !m.IsValid() || name == "" || strings.ToLower(name[:1]) == name[:1] {
		return nil, fmt.Errorf("método desconhecido: %s", name)
	}
	var raw []json.RawMessage
	if err := json.NewDecoder(body).Decode(&raw); err != nil && err != io.EOF {
		return nil, err
	}
	t := m.Type()
	if len(raw) != t.NumIn() {
		return nil, fmt.Errorf("%s espera %d argumento(s)", name, t.NumIn())
	}
	args := make([]reflect.Value, t.NumIn())
	for i := range args {
		v := reflect.New(t.In(i))
		if err := json.Unmarshal(raw[i], v.Interface()); err != nil {
			return nil, err
		}
		args[i] = v.Elem()
	}
	res := m.Call(args)
	if len(res) == 0 {
		return nil, nil
	}
	return res[0].Interface(), nil
}
