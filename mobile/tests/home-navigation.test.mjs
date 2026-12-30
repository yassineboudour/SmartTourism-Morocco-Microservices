import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

for (const [filename, expected] of [['HomeCards.tsx', 4], ['CatalogueCards.tsx', 1]]) {
test(`${filename} Link asChild never passes a raw style array to Expo Router Slot`, () => {
  const file = new URL(`../src/ui/${filename}`, import.meta.url);
  const tree = ts.createSourceFile(file.pathname, readFileSync(file, 'utf8'),
    ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  let checked = 0;
  function visit(node) {
    if (ts.isJsxElement(node) && node.openingElement.tagName.getText(tree) === 'Link' &&
      node.openingElement.attributes.properties.some(prop =>
        ts.isJsxAttribute(prop) && prop.name.getText(tree) === 'asChild')) {
      const child = node.children.find(item => ts.isJsxElement(item) || ts.isJsxSelfClosingElement(item));
      assert.ok(child);
      const element = ts.isJsxElement(child) ? child.openingElement : child;
      const style = element.attributes.properties.find(prop =>
        ts.isJsxAttribute(prop) && prop.name.getText(tree) === 'style');
      if (style?.initializer && ts.isJsxExpression(style.initializer) && style.initializer.expression) {
        checked++;
        assert.equal(ts.isArrayLiteralExpression(style.initializer.expression), false,
          `Raw style array on ${element.tagName.getText(tree)} inside Link asChild`);
      }
    }
    ts.forEachChild(node, visit);
  }
  visit(tree);
  assert.ok(checked >= expected, 'Expected the place-card and home links');
});
}
