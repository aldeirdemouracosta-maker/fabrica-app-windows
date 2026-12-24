package agent

import (
	"fmt"
	"strings"
)

// UnifiedDiff gera um diff unificado simples (3 linhas de contexto).
func UnifiedDiff(name, old, new string) string {
	if old == new {
		return ""
	}
	a, b := splitLines(old), splitLines(new)
	ops := diffOps(a, b)
	var sb strings.Builder
	fmt.Fprintf(&sb, "--- a/%s\n+++ b/%s\n", name, name)
	const ctx = 3
	i := 0
	for i < len(ops) {
		// procura a próxima mudança
		for i < len(ops) && ops[i].kind == ' ' {
			i++
		}
		if i >= len(ops) {
			break
		}
		start := max(0, i-ctx)
		end := i
		for end < len(ops) {
			if ops[end].kind != ' ' {
				end++
				continue
			}
			run := 0
			for end+run < len(ops) && ops[end+run].kind == ' ' {
				run++
			}
			if end+run >= len(ops) || run > 2*ctx {
				end = min(len(ops), end+ctx)
				break
			}
			end += run
		}
		aStart, bStart, aLen, bLen := ops[start].ai+1, ops[start].bi+1, 0, 0
		for _, op := range ops[start:end] {
			if op.kind != '+' {
				aLen++
			}
			if op.kind != '-' {
				bLen++
			}
		}
		fmt.Fprintf(&sb, "@@ -%d,%d +%d,%d @@\n", aStart, aLen, bStart, bLen)
		for _, op := range ops[start:end] {
			sb.WriteByte(op.kind)
			sb.WriteString(op.text)
			sb.WriteByte('\n')
		}
		i = end
	}
	return sb.String()
}

type diffOp struct {
	kind   byte // ' ', '-', '+'
	text   string
	ai, bi int // posição (0-based) em a e b antes desta linha
}

func splitLines(s string) []string {
	if s == "" {
		return nil
	}
	s = strings.ReplaceAll(s, "\r\n", "\n")
	return strings.Split(strings.TrimSuffix(s, "\n"), "\n")
}

func diffOps(a, b []string) []diffOp {
	// prefixo e sufixo comuns reduzem a tabela
	p := 0
	for p < len(a) && p < len(b) && a[p] == b[p] {
		p++
	}
	s := 0
	for s < len(a)-p && s < len(b)-p && a[len(a)-1-s] == b[len(b)-1-s] {
		s++
	}
	ma, mb := a[p:len(a)-s], b[p:len(b)-s]
	var ops []diffOp
	for k := 0; k < p; k++ {
		ops = append(ops, diffOp{' ', a[k], k, k})
	}
	ai, bi := p, p
	if len(ma)*len(mb) > 4_000_000 {
		for _, l := range ma {
			ops = append(ops, diffOp{'-', l, ai, bi})
			ai++
		}
		for _, l := range mb {
			ops = append(ops, diffOp{'+', l, ai, bi})
			bi++
		}
	} else {
		n, m := len(ma), len(mb)
		lcs := make([][]int32, n+1)
		for x := range lcs {
			lcs[x] = make([]int32, m+1)
		}
		for x := n - 1; x >= 0; x-- {
			for y := m - 1; y >= 0; y-- {
				if ma[x] == mb[y] {
					lcs[x][y] = lcs[x+1][y+1] + 1
				} else {
					lcs[x][y] = max(lcs[x+1][y], lcs[x][y+1])
				}
			}
		}
		x, y := 0, 0
		for x < n || y < m {
			switch {
			case x < n && y < m && ma[x] == mb[y]:
				ops = append(ops, diffOp{' ', ma[x], ai, bi})
				x, y, ai, bi = x+1, y+1, ai+1, bi+1
			case y < m && (x == n || lcs[x][y+1] >= lcs[x+1][y]):
				ops = append(ops, diffOp{'+', mb[y], ai, bi})
				y, bi = y+1, bi+1
			default:
				ops = append(ops, diffOp{'-', ma[x], ai, bi})
				x, ai = x+1, ai+1
			}
		}
	}
	for k := len(a) - s; k < len(a); k++ {
		ops = append(ops, diffOp{' ', a[k], ai, bi})
		ai, bi = ai+1, bi+1
	}
	return ops
}
