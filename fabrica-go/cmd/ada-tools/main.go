// Helper for the native Windows UI. No free-form commands.
package main

import (
	"context"
	"fabrica/internal/gates"
	"fabrica/internal/ziputil"
	"fmt"
	"os"
	"time"
)

func run(a []string) error {
	if len(a) == 3 && a[0] == "zip" {
		p, e := ziputil.Extract(a[1], a[2])
		if e == nil {
			fmt.Print(p)
		}
		return e
	}
	if len(a) == 2 && a[0] == "test" {
		r, e := gates.Run(context.Background(), a[1], nil, 120*time.Second, nil)
		if e != nil {
			return e
		}
		if len(r) == 0 {
			fmt.Println("Nenhum teste reconhecido.")
			return nil
		}
		for _, v := range r {
			fmt.Printf("%s  ·  %s  ·  %.2fs\n%s\n", v.Status, v.Name, v.Seconds, v.Output)
		}
		return nil
	}
	return fmt.Errorf("uso: AdaTools zip arquivo destino | test projeto")
}
func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprint(os.Stderr, err)
		os.Exit(1)
	}
}
