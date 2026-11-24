import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";

const require = createRequire(join(process.cwd(), "package.json"));
const ts = require("typescript");

const commentKinds = new Map([
  [ts.SyntaxKind.SingleLineCommentTrivia, "ts-line-comment"],
  [ts.SyntaxKind.MultiLineCommentTrivia, "ts-block-comment"],
]);

function scanFile(path) {
  const text = readFileSync(path, "utf8");
  const sourceFile = ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.Unknown);
  const findings = [];
  const seen = new Set();
  const visit = (node) => {
    if (ts.isJsxExpression(node) && !node.expression) {
      const body = text.slice(node.getStart(sourceFile), node.getEnd());
      if (body.includes("/*") || body.includes("//")) {
        const line = sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile)).line + 1;
        findings.push({ path, line, kind: "jsx-comment", text: body });
      }
    }
    const ranges = [
      ...(ts.getLeadingCommentRanges(text, node.getFullStart()) ?? []),
      ...(ts.getTrailingCommentRanges(text, node.getEnd()) ?? []),
    ];
    for (const range of ranges) {
      if (seen.has(range.pos)) continue;
      seen.add(range.pos);
      const line = sourceFile.getLineAndCharacterOfPosition(range.pos).line + 1;
      findings.push({ path, line, kind: commentKinds.get(range.kind) ?? "ts-comment", text: text.slice(range.pos, range.end) });
    }
    ts.forEachChild(node, visit);
  };
  visit(sourceFile);
  return findings.filter(
    (finding, index, all) => all.findIndex((f) => f.line === finding.line && f.text === finding.text) === index,
  );
}

const results = process.argv.slice(2).flatMap(scanFile);
process.stdout.write(JSON.stringify(results));
process.exit(results.length ? 1 : 0);
