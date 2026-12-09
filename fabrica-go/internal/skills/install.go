package skills

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"fabrica/internal/ziputil"
)

// Installed diz o que foi instalado.
type Installed struct {
	Skills  []string `json:"skills"`
	Plugins []string `json:"plugins"`
}

var ghRe = regexp.MustCompile(`^https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/tree/([^/]+)(/.*)?)?/?$`)

// Install instala skills/plugins de um link do GitHub, de um .zip ou de uma pasta.
// Plugins (pasta com plugin.json) vão para plugins/; skills soltas, para skills/.
func Install(src, dataDir string) (Installed, error) {
	src = strings.TrimSpace(src)
	tmp, err := os.MkdirTemp("", "fabrica-skill-")
	if err != nil {
		return Installed{}, err
	}
	defer os.RemoveAll(tmp)
	root := src
	switch {
	case strings.HasPrefix(src, "https://github.com/"):
		m := ghRe.FindStringSubmatch(src)
		if m == nil {
			return Installed{}, errors.New("link do GitHub não reconhecido (use https://github.com/dono/repositorio)")
		}
		zipPath := filepath.Join(tmp, "repo.zip")
		branches := []string{m[3]}
		if m[3] == "" {
			branches = []string{"main", "master"}
		}
		var dlErr error
		for _, b := range branches {
			if dlErr = download(fmt.Sprintf("https://codeload.github.com/%s/%s/zip/refs/heads/%s", m[1], m[2], b), zipPath); dlErr == nil {
				break
			}
		}
		if dlErr != nil {
			return Installed{}, fmt.Errorf("não consegui baixar do GitHub: %w", dlErr)
		}
		if root, err = ziputil.Extract(zipPath, filepath.Join(tmp, "x")); err != nil {
			return Installed{}, err
		}
		if m[4] != "" { // só uma subpasta do repositório
			root = filepath.Join(root, filepath.FromSlash(strings.Trim(m[4], "/")))
		}
	case strings.HasPrefix(src, "http://") || strings.HasPrefix(src, "https://"):
		return Installed{}, errors.New("só links do GitHub são aceitos; para outros, baixe o .zip e instale pelo arquivo")
	case ziputil.IsZip(src):
		if root, err = ziputil.Extract(src, filepath.Join(tmp, "x")); err != nil {
			return Installed{}, err
		}
	}
	st, err := os.Stat(root)
	if err != nil || !st.IsDir() {
		return Installed{}, fmt.Errorf("não achei a pasta: %s", src)
	}
	return installFrom(root, dataDir)
}

func installFrom(root, dataDir string) (Installed, error) {
	var res Installed
	// plugin na raiz?
	if p, err := readPlugin(root); err == nil {
		dest := filepath.Join(PluginsDir(dataDir), safeDirName(p.Name))
		if err := replaceDir(root, dest); err != nil {
			return res, err
		}
		res.Plugins = append(res.Plugins, p.Name)
		return res, nil
	}
	// catálogo de plugins do Claude Code (.claude-plugin/marketplace.json)
	marketDirs, err := installMarketplace(root, dataDir, &res)
	if err != nil {
		return res, err
	}
	// senão, cada pasta de plugin vira um plugin e cada pasta com SKILL.md, uma skill
	err = filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
		if err != nil || !d.IsDir() {
			return nil
		}
		if marketDirs[p] {
			return filepath.SkipDir
		}
		if strings.HasPrefix(d.Name(), ".") && p != root && d.Name() != ".agents" && d.Name() != ".claude" {
			return filepath.SkipDir
		}
		if pl, err := readPlugin(p); err == nil && p != root {
			if err := replaceDir(p, filepath.Join(PluginsDir(dataDir), safeDirName(pl.Name))); err != nil {
				return err
			}
			res.Plugins = append(res.Plugins, pl.Name)
			return filepath.SkipDir
		}
		b, err := os.ReadFile(filepath.Join(p, "SKILL.md"))
		if err != nil {
			return nil
		}
		name, _, _, perr := Parse(string(b))
		if perr != nil || !nameRe.MatchString(name) {
			return nil
		}
		if err := replaceDir(p, filepath.Join(SkillsDir(dataDir), name)); err != nil {
			return err
		}
		res.Skills = append(res.Skills, name)
		return filepath.SkipDir
	})
	if err != nil {
		return res, err
	}
	if len(res.Skills) == 0 && len(res.Plugins) == 0 {
		return res, errors.New("não achei nenhuma skill (pasta com SKILL.md) nem plugin (plugin.json)")
	}
	return res, nil
}

// installMarketplace instala os plugins listados em .claude-plugin/marketplace.json
// que estão no próprio repositório ("source": "./plugins/nome"). Plugin sem
// plugin.json ganha um, com o nome e a descrição do catálogo.
func installMarketplace(root, dataDir string, res *Installed) (map[string]bool, error) {
	done := map[string]bool{}
	b, err := os.ReadFile(filepath.Join(root, ".claude-plugin", "marketplace.json"))
	if err != nil {
		return done, nil
	}
	var mk struct {
		Plugins []struct {
			Name        string          `json:"name"`
			Description string          `json:"description"`
			Source      json.RawMessage `json:"source"`
		} `json:"plugins"`
	}
	if json.Unmarshal(b, &mk) != nil {
		return done, nil
	}
	for _, pl := range mk.Plugins {
		var src string
		if json.Unmarshal(pl.Source, &src) != nil || !strings.HasPrefix(src, "./") || pl.Name == "" {
			continue // plugins de outros repositórios ficam de fora
		}
		dir := filepath.Join(root, filepath.FromSlash(strings.TrimPrefix(src, "./")))
		if rel, err := filepath.Rel(root, dir); err != nil || strings.HasPrefix(rel, "..") {
			continue
		}
		if st, err := os.Stat(dir); err != nil || !st.IsDir() {
			continue
		}
		dest := filepath.Join(PluginsDir(dataDir), safeDirName(pl.Name))
		if err := replaceDir(dir, dest); err != nil {
			return done, err
		}
		if _, err := readPlugin(dest); err != nil {
			meta, _ := json.Marshal(map[string]string{"name": pl.Name, "description": pl.Description})
			_ = os.WriteFile(filepath.Join(dest, "plugin.json"), meta, 0o644)
		}
		res.Plugins = append(res.Plugins, pl.Name)
		done[dir] = true
	}
	return done, nil
}

func safeDirName(s string) string {
	s = strings.ToLower(regexp.MustCompile(`[^A-Za-z0-9_-]+`).ReplaceAllString(s, "-"))
	if s == "" {
		return "plugin"
	}
	return s
}

func download(url, dest string) error {
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	f, err := os.Create(dest)
	if err != nil {
		return err
	}
	defer f.Close()
	n, err := io.Copy(f, io.LimitReader(resp.Body, 100<<20+1))
	if n > 100<<20 {
		return errors.New("arquivo maior que 100 MB")
	}
	return err
}

// replaceDir copia src para dest (substituindo uma instalação anterior).
func replaceDir(src, dest string) error {
	if err := os.RemoveAll(dest); err != nil {
		return err
	}
	return filepath.WalkDir(src, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(src, p)
		target := filepath.Join(dest, rel)
		if d.IsDir() {
			if d.Name() == ".git" {
				return filepath.SkipDir
			}
			return os.MkdirAll(target, 0o755)
		}
		if !d.Type().IsRegular() {
			return nil
		}
		b, err := os.ReadFile(p)
		if err != nil {
			return err
		}
		return os.WriteFile(target, b, 0o644)
	})
}

// Remove apaga uma skill instalada pelo usuário ou um plugin.
func Remove(dataDir, name string) error {
	if p, ok := strings.CutPrefix(name, "plugin:"); ok {
		for _, pl := range Plugins(dataDir, nil) {
			if pl.Name == p {
				return os.RemoveAll(pl.Dir)
			}
		}
		return fmt.Errorf("plugin %s não encontrado", p)
	}
	if !nameRe.MatchString(name) {
		return errors.New("nome de skill inválido")
	}
	dir := filepath.Join(SkillsDir(dataDir), name)
	if _, err := os.Stat(dir); err != nil {
		return fmt.Errorf("skill %s não é instalada pelo usuário (embutidas e do projeto não são apagadas aqui)", name)
	}
	return os.RemoveAll(dir)
}
