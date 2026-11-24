// Command goimports prints the imports of each Go file named on stdin,
// using Go's own parser. The evaluation uses it as ground truth.
//
// Input: one file path per line. Output: JSON {"path": ["import", ...]}.
package main

import (
	"bufio"
	"encoding/json"
	"go/parser"
	"go/token"
	"os"
	"strconv"
)

func main() {
	out := map[string][]string{}
	fset := token.NewFileSet()
	sc := bufio.NewScanner(os.Stdin)
	for sc.Scan() {
		path := sc.Text()
		f, err := parser.ParseFile(fset, path, nil, parser.ImportsOnly)
		if err != nil {
			continue
		}
		imports := []string{}
		for _, spec := range f.Imports {
			if p, err := strconv.Unquote(spec.Path.Value); err == nil {
				imports = append(imports, p)
			}
		}
		out[path] = imports
	}
	_ = json.NewEncoder(os.Stdout).Encode(out)
}
