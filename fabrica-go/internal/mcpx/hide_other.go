//go:build !windows

package mcpx

import "os/exec"

func hideConsole(*exec.Cmd) {}
