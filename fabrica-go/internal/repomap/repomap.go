// Package repomap faz o "mapa do código" (ideia do Aider): para cada arquivo,
// as principais definições (funções, classes, tipos), com os arquivos mais
// usados pelo resto do projeto primeiro, cortado num orçamento de caracteres.
// Assim um modelo pequeno sabe onde está cada coisa sem ler arquivo por arquivo.
package repomap

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"sync"
	"time"
)

// Definições por linguagem (expressões simples, sem compilar nada).
var defs = map[string][]*regexp.Regexp{
	".py": {
		regexp.MustCompile(`^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)`),
		regexp.MustCompile(`^\s*class\s+([A-Za-z_]\w*)`),
	},
	".go": {
		regexp.MustCompile(`^func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)`),
		regexp.MustCompile(`^type\s+([A-Za-z_]\w*)`),
	},
	".js": jsDefs, ".jsx": jsDefs, ".ts": jsDefs, ".tsx": jsDefs, ".mjs": jsDefs, ".vue": jsDefs, ".svelte": jsDefs,
	".rs": {
		regexp.MustCompile(`^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)`),
		regexp.MustCompile(`^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait|type)\s+([A-Za-z_]\w*)`),
	},
	".java": csDefs, ".cs": csDefs, ".kt": csDefs,
	".c": cDefs, ".h": cDefs, ".cpp": cDefs, ".hpp": cDefs, ".cc": cDefs,
	".lua": {
		regexp.MustCompile(`^\s*(?:local\s+)?function\s+([A-Za-z_][\w.:]*)`),
		regexp.MustCompile(`^\s*(?:local\s+)?([A-Za-z_][\w.]*)\s*=\s*function\b`),
	},
	".php": {
		regexp.MustCompile(`^\s*(?:public|private|protected|static|\s)*function\s+([A-Za-z_]\w*)`),
		regexp.MustCompile(`^\s*(?:abstract\s+|final\s+)?class\s+([A-Za-z_]\w*)`),
	},
	".rb": {
		regexp.MustCompile(`^\s*def\s+(?:self\.)?([A-Za-z_]\w*[?!]?)`),
		regexp.MustCompile(`^\s*(?:class|module)\s+([A-Z]\w*)`),
	},
	".gd": {
		regexp.MustCompile(`^\s*func\s+([A-Za-z_]\w*)`),
		regexp.MustCompile(`^\s*class_name\s+([A-Za-z_]\w*)`),
	},
}

var jsDefs = []*regexp.Regexp{
	regexp.MustCompile(`^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\*?\s+([A-Za-z_$][\w$]*)`),
	regexp.MustCompile(`^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)`),
	regexp.MustCompile(`^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>`),
	regexp.MustCompile(`^\s*(?:export\s+)?(?:interface|type|enum)\s+([A-Za-z_$][\w$]*)`),
}

var csDefs = []*regexp.Regexp{
	regexp.MustCompile(`^\s*(?:public|private|protected|internal|static|final|abstract|sealed|partial|data|open|\s)*(?:class|interface|enum|record|struct|object)\s+([A-Za-z_]\w*)`),
	regexp.MustCompile(`^\s*(?:public|private|protected|internal|static|final|abstract|override|virtual|async|suspend|\s)+[\w<>\[\],.? ]+\s+([A-Za-z_]\w*)\s*\([^;]*$`),
	regexp.MustCompile(`^\s*fun\s+([A-Za-z_]\w*)`),
}

var cDefs = []*regexp.Regexp{
	regexp.MustCompile(`^(?:static\s+|inline\s+|extern\s+)*[A-Za-z_][\w\s\*&:<>,]*?\b([A-Za-z_]\w*)\s*\([^;]*\)\s*(?:const\s*)?\{?\s*$`),
	regexp.MustCompile(`^\s*(?:typedef\s+)?(?:struct|class|enum|union)\s+([A-Za-z_]\w*)`),
}

var skipDirs = map[string]bool{
	".git": true, "node_modules": true, ".venv": true, "venv": true, "__pycache__": true, ".fabrica": true,
	"dist": true, "build": true, "target": true, "bin": true, "obj": true, "vendor": true, ".idea": true, ".vs": true,
}

var words = regexp.MustCompile(`[A-Za-z_][A-Za-z0-9_]{2,}`)

// Palavras comuns que não contam como "uso" de uma definição.
var common = map[string]bool{"main": true, "init": true, "__init__": true, "self": true, "test": true, "get": true,
	"set": true, "run": true, "new": true, "update": true, "draw": true, "start": true, "close": true, "open": true}

type fileInfo struct {
	rel  string
	defs []string
	size int
}

type cacheEntry struct {
	mod  time.Time
	size int64
	info fileInfo
	toks map[string]bool
}

var (
	cacheMu sync.Mutex
	cache   = map[string]cacheEntry{}
)

// Build monta o mapa do projeto em root, em até budget caracteres.
func Build(root string, budget int) string {
	var files []fileInfo
	tokens := map[string]map[string]bool{} // arquivo -> palavras usadas
	count := 0
	_ = filepath.WalkDir(root, func(p string, d os.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		if d.IsDir() {
			if p != root && (skipDirs[d.Name()] || strings.HasPrefix(d.Name(), ".")) {
				return filepath.SkipDir
			}
			return nil
		}
		if count >= 3000 {
			return filepath.SkipAll
		}
		count++
		rel, _ := filepath.Rel(root, p)
		rel = filepath.ToSlash(rel)
		fi, toks := scan(p, rel)
		files = append(files, fi)
		if toks != nil {
			tokens[rel] = toks
		}
		return nil
	})
	// relevância: quantos OUTROS arquivos usam as definições deste
	owner := map[string]string{}
	for _, f := range files {
		for _, d := range f.defs {
			if _, dup := owner[d]; !dup && !common[strings.ToLower(d)] {
				owner[d] = f.rel
			}
		}
	}
	score := map[string]int{}
	for user, toks := range tokens {
		for w := range toks {
			if o, ok := owner[w]; ok && o != user {
				score[o]++
			}
		}
	}
	sort.SliceStable(files, func(i, j int) bool {
		si, sj := score[files[i].rel], score[files[j].rel]
		if si != sj {
			return si > sj
		}
		if (len(files[i].defs) > 0) != (len(files[j].defs) > 0) {
			return len(files[i].defs) > 0
		}
		return files[i].rel < files[j].rel
	})
	var sb strings.Builder
	omitted := 0
	for _, f := range files {
		line := f.rel
		if len(f.defs) > 0 {
			ds := f.defs
			extra := ""
			if len(ds) > 12 {
				extra = fmt.Sprintf(", … +%d", len(ds)-12)
				ds = ds[:12]
			}
			line += ": " + strings.Join(ds, ", ") + extra
		}
		if sb.Len()+len(line)+1 > budget {
			omitted++
			continue
		}
		sb.WriteString(line + "\n")
	}
	if omitted > 0 {
		fmt.Fprintf(&sb, "[… mais %d arquivo(s); use list_files/search]\n", omitted)
	}
	return sb.String()
}

func scan(path, rel string) (fileInfo, map[string]bool) {
	st, err := os.Stat(path)
	if err != nil {
		return fileInfo{rel: rel}, nil
	}
	cacheMu.Lock()
	c, ok := cache[path]
	cacheMu.Unlock()
	if ok && c.mod.Equal(st.ModTime()) && c.size == st.Size() {
		c.info.rel = rel
		return c.info, c.toks
	}
	fi := fileInfo{rel: rel, size: int(st.Size())}
	res, known := defs[strings.ToLower(filepath.Ext(path))]
	var toks map[string]bool
	if known && st.Size() < 512*1024 {
		b, err := os.ReadFile(path)
		if err == nil {
			seen := map[string]bool{}
			toks = map[string]bool{}
			for _, line := range strings.Split(string(b), "\n") {
				for _, re := range res {
					if m := re.FindStringSubmatch(line); m != nil && !seen[m[1]] && !isKeyword(m[1]) {
						seen[m[1]] = true
						fi.defs = append(fi.defs, m[1])
						break
					}
				}
				for _, w := range words.FindAllString(line, -1) {
					toks[w] = true
				}
			}
		}
	}
	cacheMu.Lock()
	cache[path] = cacheEntry{mod: st.ModTime(), size: st.Size(), info: fi, toks: toks}
	cacheMu.Unlock()
	return fi, toks
}

var keywords = map[string]bool{"if": true, "for": true, "while": true, "switch": true, "return": true, "catch": true,
	"else": true, "sizeof": true, "new": true, "delete": true}

func isKeyword(s string) bool { return keywords[s] }
