import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import ts from '../../frontend/node_modules/typescript/lib/typescript.js'

const origin = process.argv[2] ?? 'http://127.0.0.1:8006'
const response = await fetch(new URL('/openapi.json',origin))
assert(response.ok,'Cannot read the API schema')
const document = await response.json()
const apiRoot = '/tongyan/api/v1'
const normalized = pattern => pattern.replace(/\{[^}]+\}/g,'{}')
const backend = new Set(
  Object.entries(document.paths)
    .filter(([path]) => path.startsWith(apiRoot+'/') && !['/live','/health'].includes(path.slice(apiRoot.length)))
    .flatMap(([path,operations]) =>
      Object.keys(operations).filter(method => ['get','post','put','delete'].includes(method))
        .map(method => method.toUpperCase()+' '+normalized(path.slice(apiRoot.length)))),
)
const source = new URL('./client.ts',import.meta.url)
const tree = ts.createSourceFile('client.ts',await readFile(source,'utf8'),ts.ScriptTarget.ESNext,true)
const client = new Set()
function staticPath(expression) {
  if (ts.isStringLiteralLike(expression)) return expression.text
  if (ts.isTemplateExpression(expression)) {
    return expression.head.text + expression.templateSpans.map(span => '{}'+span.literal.text).join('')
  }
  if (ts.isCallExpression(expression) && expression.expression.getText(tree)==='withQuery') {
    return staticPath(expression.arguments[0])
  }
  throw new TypeError('Unsupported SDK route: '+expression.getText(tree))
}
function visit(node) {
  if (ts.isCallExpression(node) && node.expression.getText(tree)==='send') {
    assert(ts.isStringLiteralLike(node.arguments[0]),'SDK HTTP method must be explicit')
    client.add(node.arguments[0].text+' '+staticPath(node.arguments[1]))
  }
  ts.forEachChild(node,visit)
}
visit(tree)
assert.deepEqual([...client].sort(),[...backend].sort())
console.log('PASS: all '+backend.size+' business routes match the running service')
