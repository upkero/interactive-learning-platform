#!/usr/bin/env tsx
/**
 * Check that all translation keys are synchronized between ru.json and en.json.
 * Also validates:
 * - Completeness of errors.* relative to client, HTTP and document parsing error codes
 * - That all literal keys from t('...') / tErrors('...') / tCommon('...') / useTranslations('ns')
 *   calls in frontend/src/ exist in both dictionaries.
 * Exits with non-zero code if keys are missing in either file.
 */

import fs from "node:fs";
import path from "node:path";
import ts from "typescript";

const messagesDir = path.resolve(
  import.meta.dirname,
  "../src/shared/i18n/messages"
);
const ruPath = path.join(messagesDir, "ru.json");
const enPath = path.join(messagesDir, "en.json");
const schemaPath = path.resolve(
  import.meta.dirname,
  "../src/shared/api/schema.d.ts"
);
const srcDir = path.resolve(import.meta.dirname, "../src");

function loadJson(filePath: string): Record<string, unknown> {
  const content = fs.readFileSync(filePath, "utf-8");
  return JSON.parse(content);
}

function getAllKeys(obj: Record<string, unknown>, prefix = ""): Set<string> {
  const keys = new Set<string>();
  for (const [key, value] of Object.entries(obj)) {
    const fullKey = prefix ? `${prefix}.${key}` : key;
    keys.add(fullKey);
    if (value && typeof value === "object" && !Array.isArray(value)) {
      const nestedKeys = getAllKeys(value as Record<string, unknown>, fullKey);
      for (const k of nestedKeys) keys.add(k);
    }
  }
  return keys;
}

function extractErrorCodesFromSchema(
  enumName: "ErrorCode" | "DocumentErrorCode"
): string[] {
  const content = fs.readFileSync(schemaPath, "utf-8");
  const errorCodeMatch = content.match(
    new RegExp(`^\\s+${enumName}:\\s*([^;]+);`, "m")
  );
  if (!errorCodeMatch) {
    throw new Error(`Could not find ${enumName} enum in schema.d.ts`);
  }
  const enumContent = errorCodeMatch[1];
  const codes = enumContent
    .split("|")
    .map((s) => s.trim().replace(/['"]/g, ""))
    .filter((s) => s.length > 0 && !s.startsWith("/"));
  return codes;
}

const ruKeys = getAllKeys(loadJson(ruPath));
const enKeys = getAllKeys(loadJson(enPath));
let hasErrors = false;

function checkKey(key: string, context: string) {
  for (const [locale, keys] of [
    ["ru", ruKeys],
    ["en", enKeys],
  ] as const) {
    if (!keys.has(key)) {
      console.error(`${context}: "${key}" missing in ${locale}.json`);
      hasErrors = true;
    }
  }
}

for (const key of new Set([...ruKeys, ...enKeys])) checkKey(key, "Dictionary");

function checkTranslationCalls() {
  const configPath = path.resolve(import.meta.dirname, "../tsconfig.json");
  const config = ts.readConfigFile(configPath, ts.sys.readFile);
  if (config.error)
    throw new Error(
      ts.flattenDiagnosticMessageText(config.error.messageText, "\n")
    );
  const parsed = ts.parseJsonConfigFileContent(
    config.config,
    ts.sys,
    path.dirname(configPath)
  );
  const sources = parsed.fileNames.filter(
    (file) =>
      file.startsWith(srcDir + path.sep) &&
      !file.endsWith(".d.ts") &&
      !/[.](test|spec)[.]/.test(file)
  );
  const program = ts.createProgram(sources, {
    ...parsed.options,
    noResolve: true,
    noLib: true,
  });
  const checker = program.getTypeChecker();
  const translators = new Map<ts.Symbol, string>();
  const calls: ts.CallExpression[] = [];

  for (const file of program.getSourceFiles()) {
    function visit(node: ts.Node) {
      if (ts.isCallExpression(node) && ts.isIdentifier(node.expression)) {
        const { text } = node.expression;
        if (text === "useTranslations" || text === "getTranslations") {
          let argument = node.arguments[0];
          if (argument && ts.isObjectLiteralExpression(argument)) {
            const namespace = argument.properties.find(
              (property) =>
                ts.isPropertyAssignment(property) &&
                property.name.getText(file) === "namespace"
            );
            if (namespace && ts.isPropertyAssignment(namespace))
              argument = namespace.initializer;
          }
          const prefix =
            argument && ts.isStringLiteralLike(argument) ? argument.text : "";
          if (prefix) checkKey(prefix, path.relative(srcDir, file.fileName));
          const parent = ts.isAwaitExpression(node.parent)
            ? node.parent.parent
            : node.parent;
          if (ts.isVariableDeclaration(parent)) {
            const symbol = checker.getSymbolAtLocation(parent.name);
            if (symbol) translators.set(symbol, prefix);
          }
        } else {
          calls.push(node);
        }
      }
      ts.forEachChild(node, visit);
    }
    visit(file);
  }

  for (const call of calls) {
    const symbol = checker.getSymbolAtLocation(call.expression);
    const prefix = symbol ? translators.get(symbol) : undefined;
    const argument = call.arguments[0];
    if (prefix === undefined || !argument || !ts.isStringLiteralLike(argument))
      continue;
    const file = call.getSourceFile();
    const line = file.getLineAndCharacterOfPosition(call.getStart()).line + 1;
    const key = prefix ? `${prefix}.${argument.text}` : argument.text;
    checkKey(key, `${path.relative(srcDir, file.fileName)}:${line}`);
  }
}

checkTranslationCalls();

// A failed document and an HTTP response expose separate enums.
const translatedErrorCodes = [
  ...new Set([
    ...extractErrorCodesFromSchema("ErrorCode"),
    ...extractErrorCodesFromSchema("DocumentErrorCode"),
    "network_error",
    "unknown_error",
  ]),
];
const errorKeysInRu = [...ruKeys]
  .filter((k) => k.startsWith("errors."))
  .map((k) => k.replace("errors.", ""));
const errorKeysInEn = [...enKeys]
  .filter((k) => k.startsWith("errors."))
  .map((k) => k.replace("errors.", ""));

const missingErrorKeysInRu = translatedErrorCodes.filter(
  (code) => !errorKeysInRu.includes(code)
);
const missingErrorKeysInEn = translatedErrorCodes.filter(
  (code) => !errorKeysInEn.includes(code)
);
const extraErrorKeysInRu = errorKeysInRu.filter(
  (code) => !translatedErrorCodes.includes(code)
);
const extraErrorKeysInEn = errorKeysInEn.filter(
  (code) => !translatedErrorCodes.includes(code)
);

if (missingErrorKeysInRu.length > 0) {
  console.error("❌ Error codes missing in ru.json errors:* :");
  for (const code of missingErrorKeysInRu) {
    console.error(`  - errors.${code}`);
  }
  hasErrors = true;
}

if (missingErrorKeysInEn.length > 0) {
  console.error("❌ Error codes missing in en.json errors:* :");
  for (const code of missingErrorKeysInEn) {
    console.error(`  - errors.${code}`);
  }
  hasErrors = true;
}

if (extraErrorKeysInRu.length > 0) {
  console.error(
    "❌ Extra error codes in ru.json not in the HTTP or document error contracts:"
  );
  for (const code of extraErrorKeysInRu) {
    console.error(`  - errors.${code}`);
  }
  hasErrors = true;
}

if (extraErrorKeysInEn.length > 0) {
  console.error(
    "❌ Extra error codes in en.json not in the HTTP or document error contracts:"
  );
  for (const code of extraErrorKeysInEn) {
    console.error(`  - errors.${code}`);
  }
  hasErrors = true;
}

if (!hasErrors) {
  console.log(
    "✅ All translation keys are synchronized between ru.json and en.json"
  );
  console.log(
    "✅ All HTTP, document and client error codes are covered in errors.*"
  );
  console.log("✅ All translation namespaces and literal keys are valid");
}

process.exit(hasErrors ? 1 : 0);
