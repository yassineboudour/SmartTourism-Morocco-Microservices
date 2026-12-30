import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';
import { dark, light } from '../src/ui/palette.ts';
import { formatDistance, isRtl, rtlTextStyle, translate } from '../src/services/language.ts';
import { assistantError } from '../src/services/assistantConversation.ts';
import { ApiError } from '../src/services/http.ts';
import { Session } from '../src/services/session.ts';

function hexToRgb(hex) {
  const clean = hex.replace('#', '').slice(0, 6);
  return [
    parseInt(clean.slice(0, 2), 16),
    parseInt(clean.slice(2, 4), 16),
    parseInt(clean.slice(4, 6), 16),
  ];
}

function relativeLuminance(hex) {
  const channels = hexToRgb(hex).map(channel => {
    const s = channel / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrastRatio(fg, bg) {
  const l1 = relativeLuminance(fg);
  const l2 = relativeLuminance(bg);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

function listTsxFiles(dir) {
  const results = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...listTsxFiles(full));
    } else if (entry.name.endsWith('.tsx')) {
      results.push(full);
    }
  }
  return results;
}

const mobileRoot = fileURLToPath(new URL('..', import.meta.url));

test('WCAG AA contrast (>= 4.5:1) holds for light and dark palettes', () => {
  const pairs = [
    ['ink', 'canvas'],
    ['ink', 'white'],
    ['ink', 'pale'],
    ['ink', 'warningBg'],
    ['muted', 'canvas'],
    ['muted', 'white'],
    ['muted', 'pale'],
    ['green', 'canvas'],
    ['green', 'white'],
    ['green', 'pale'],
    ['white', 'green'],
    ['copper', 'canvas'],
    ['copper', 'white'],
    ['copper', 'warningBg'],
    ['danger', 'canvas'],
    ['danger', 'white'],
    ['brandMarkIcon', 'green'],
    ['white', 'copper'],
    ['heroTitle', 'heroScrim'],
    ['heroCopy', 'heroScrim'],
  ];

  for (const [name, palette] of [['light', light], ['dark', dark]]) {
    for (const [fgKey, bgKey] of pairs) {
      const ratio = contrastRatio(palette[fgKey], palette[bgKey]);
      assert.ok(
        ratio >= 4.5,
        `${name} palette contrast too low for ${fgKey} (${palette[fgKey]}) on ${bgKey} (${palette[bgKey]}): ${ratio.toFixed(2)}:1`,
      );
    }
  }
});

test('no hardcoded light warning background or dark-canvas checks remain in UI/screens', () => {
  const files = [
    ...listTsxFiles(join(mobileRoot, 'app')),
    ...listTsxFiles(join(mobileRoot, 'src/ui')),
  ];
  for (const file of files) {
    const content = readFileSync(file, 'utf8');
    assert.ok(!content.includes('#F7EBDD'), `Hardcoded #F7EBDD found in ${file}`);
    assert.ok(!content.includes("colors.canvas === '#101915'"), `Hardcoded dark check found in ${file}`);
  }
});

test('every TextInput in app/ and src/ui/ sets placeholderTextColor', () => {
  const files = [
    ...listTsxFiles(join(mobileRoot, 'app')),
    ...listTsxFiles(join(mobileRoot, 'src/ui')),
  ];
  let inputCount = 0;
  for (const file of files) {
    const source = readFileSync(file, 'utf8');
    const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
    function visit(node) {
      if (ts.isJsxSelfClosingElement(node) && node.tagName.getText(tree) === 'TextInput') {
        inputCount++;
        const hasPlaceholderColor = node.attributes.properties.some(
          prop => ts.isJsxAttribute(prop) && prop.name.getText(tree) === 'placeholderTextColor',
        );
        assert.ok(hasPlaceholderColor, `TextInput missing placeholderTextColor in ${file}`);
      }
      ts.forEachChild(node, visit);
    }
    visit(tree);
  }
  assert.ok(inputCount >= 10, `Expected >= 10 TextInputs checked, got ${inputCount}`);
});

test('all 12 catalog categories and new Lot 2 keys translate in FR, EN, and AR', () => {
  const catalogCategories = [
    'Attraction touristique',
    'Château / fortification',
    "Galerie d'art",
    'Jardin',
    'Montagne',
    'Monument historique',
    'Musée',
    'Parc',
    'Plage',
    'Point de vue',
    'Porte historique',
    'Site archéologique',
  ];
  for (const category of catalogCategories) {
    assert.equal(translate('fr', category), category);
    assert.notEqual(translate('en', category), category, `Missing EN translation for ${category}`);
    assert.notEqual(translate('ar', category), category, `Missing AR translation for ${category}`);
  }

  const newKeys = [
    'allCategories', 'zoomInMap', 'zoomOutMap', 'locateMe', 'locating',
    'groupedPlaces', 'kmUnit', 'mUnit', 'madUnit', 'useMyLocation',
    'maxInterests', 'coldStartNote', 'distanceReference', 'limitationPrefix',
    'suggestionRank', 'filtersUnavailable', 'extractiveReply', 'citedPlaceSource',
    'sourceUnavailable', 'openSource', 'limitationsLabel', 'missingInfoLabel',
    'tryAgain', 'favoritesStorageError', 'coordinatesUnavailable', 'referenceYear',
    'publishedApproval', 'recordedYear', 'publishedLanguages', 'yearLabel',
    'periodLabel', 'publishedValue', 'aggregatedValue', 'officialSource',
    'sessionExpired',
  ];
  for (const key of newKeys) {
    for (const lang of ['fr', 'en', 'ar']) {
      assert.notEqual(translate(lang, key, 3), key, `Missing ${lang} translation for ${key}`);
    }
  }

  const raw418 = assistantError(new ApiError('http', 418));
  assert.match(translate('fr', raw418), /418/);
  assert.match(translate('en', raw418), /error 418/i);
  assert.match(translate('ar', raw418), /418/);
});

test('RTL helpers, formatDistance, Safe Area, and directional icons are wired properly', () => {
  assert.equal(isRtl('fr'), false);
  assert.equal(isRtl('en'), false);
  assert.equal(isRtl('ar'), true);
  assert.deepEqual(rtlTextStyle('ar'), { textAlign: 'right', writingDirection: 'rtl' });
  assert.deepEqual(rtlTextStyle('fr'), { textAlign: 'left', writingDirection: 'ltr' });

  assert.match(formatDistance(0.45, 'fr'), /450\s*m/);
  assert.match(formatDistance(0.45, 'ar'), /م/);
  assert.match(formatDistance(2.3, 'en'), /2\.3\s*km/);
  assert.match(formatDistance(2.3, 'ar'), /كم/);

  const explore = readFileSync(join(mobileRoot, 'app/(tabs)/explore.tsx'), 'utf8');
  assert.match(explore, /direction:\s*isRtl\s*\?\s*'rtl'\s*:\s*'ltr'/);

  const map = readFileSync(join(mobileRoot, 'app/(tabs)/map.tsx'), 'utf8');
  assert.match(map, /direction:\s*isRtl\s*\?\s*'rtl'\s*:\s*'ltr'/);
  assert.match(map, /mapActionsRtl/);

  const homeCards = readFileSync(join(mobileRoot, 'src/ui/HomeCards.tsx'), 'utf8');
  assert.match(homeCards, /isRtl\s*\?\s*'chevron-back'\s*:\s*'chevron-forward'/);
  assert.match(homeCards, /isRtl\s*\?\s*'arrow-back'\s*:\s*'arrow-forward'/);
  assert.match(homeCards, /borderTopEndRadius/);

  const catalogueCards = readFileSync(join(mobileRoot, 'src/ui/CatalogueCards.tsx'), 'utf8');
  assert.match(catalogueCards, /isRtl\s*\?\s*'chevron-back'\s*:\s*'chevron-forward'/);

  const travelIndex = readFileSync(join(mobileRoot, 'app/travel/index.tsx'), 'utf8');
  assert.match(travelIndex, /isRtl\s*\?\s*'chevron-back'\s*:\s*'chevron-forward'/);

  const trip = readFileSync(join(mobileRoot, 'app/trip/index.tsx'), 'utf8');
  assert.match(trip, /<Screen top=\{false\}>/);
  assert.match(trip, /numberBadge/);
  assert.match(trip, /sessionExpired/);
});

test('no Link asChild in app/ or src/ui/ passes a raw style array to Expo Router Slot', () => {
  const files = [
    ...listTsxFiles(join(mobileRoot, 'app')),
    ...listTsxFiles(join(mobileRoot, 'src/ui')),
  ];
  let totalLinks = 0;
  for (const file of files) {
    const source = readFileSync(file, 'utf8');
    const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
    function visit(node) {
      if (ts.isJsxElement(node) && node.openingElement.tagName.getText(tree) === 'Link' &&
        node.openingElement.attributes.properties.some(prop =>
          ts.isJsxAttribute(prop) && prop.name.getText(tree) === 'asChild')) {
        totalLinks++;
        const child = node.children.find(item => ts.isJsxElement(item) || ts.isJsxSelfClosingElement(item));
        assert.ok(child, `Missing child inside Link asChild in ${file}`);
        const element = ts.isJsxElement(child) ? child.openingElement : child;
        const style = element.attributes.properties.find(prop =>
          ts.isJsxAttribute(prop) && prop.name.getText(tree) === 'style');
        if (style?.initializer && ts.isJsxExpression(style.initializer) && style.initializer.expression) {
          assert.equal(
            ts.isArrayLiteralExpression(style.initializer.expression),
            false,
            `Raw style array on ${element.tagName.getText(tree)} inside Link asChild in ${file}`,
          );
        }
      }
      ts.forEachChild(node, visit);
    }
    visit(tree);
  }
  assert.ok(totalLinks >= 10, `Expected >= 10 Link asChild elements, got ${totalLinks}`);
});

const A = 'a'.repeat(64), B = 'b'.repeat(64), C = 'c'.repeat(64), D = 'd'.repeat(64);
const user = { id: 'id', display_name: 'Test', email: 'test@example.invalid' };
const tokens = (access, refresh) => ({ access_token: access, refresh_token: refresh, expires_in: 900 });

function makeSession(initial = null) {
  let saved = initial;
  let expiredCalls = 0;
  const vault = {
    read: async () => saved,
    save: async token => { saved = token; },
    clear: async () => { saved = null; },
  };
  const api = {
    login: async () => tokens(A, B),
    me: async () => user,
    refresh: async () => tokens(C, D),
    logout: async () => undefined,
  };
  const session = new Session(api, vault, () => { expiredCalls++; });
  return { session, api, vault, getSaved: () => saved, getExpired: () => expiredCalls };
}

test('session notifies onExpired once when authorized 401 and refresh 401', async () => {
  const { session, api, getSaved, getExpired } = makeSession(B);
  await session.signIn('test@example.invalid', 'valid-password');
  api.refresh = async () => { throw new ApiError('http', 401); };
  await assert.rejects(
    session.authorized(async () => { throw new ApiError('http', 401); }),
    { status: 401 },
  );
  assert.equal(getSaved(), null);
  assert.equal(getExpired(), 1);
});

test('session notifies onExpired once when retry after refresh still returns 401', async () => {
  const { session, api, getSaved, getExpired } = makeSession(B);
  await session.signIn('test@example.invalid', 'valid-password');
  api.refresh = async () => tokens(C, D);
  await assert.rejects(
    session.authorized(async () => { throw new ApiError('http', 401); }),
    { status: 401 },
  );
  assert.equal(getSaved(), null);
  assert.equal(getExpired(), 1);
});

test('session preserves vault and skips onExpired on network or 500 errors', async () => {
  const { session, api, getSaved, getExpired } = makeSession(B);
  await session.signIn('test@example.invalid', 'valid-password');
  await assert.rejects(
    session.authorized(async () => { throw new ApiError('network'); }),
    { kind: 'network' },
  );
  await assert.rejects(
    session.authorized(async () => { throw new ApiError('http', 500); }),
    { status: 500 },
  );
  api.refresh = async () => { throw new ApiError('timeout'); };
  await assert.rejects(
    session.authorized(async () => { throw new ApiError('http', 401); }),
    { kind: 'timeout' },
  );
  assert.equal(getSaved(), B);
  assert.equal(getExpired(), 0);
});

test('session signOut clears vault without invoking onExpired', async () => {
  const { session, getSaved, getExpired } = makeSession(B);
  await session.signIn('test@example.invalid', 'valid-password');
  assert.equal(await session.signOut(), true);
  assert.equal(getSaved(), null);
  assert.equal(getExpired(), 0);
});

test('session profile 401 + refresh 401 clears vault and notifies onExpired once', async () => {
  const { session, api, getSaved, getExpired } = makeSession(B);
  api.refresh = async () => { throw new ApiError('http', 401); };
  await assert.rejects(session.profile(), { status: 401 });
  assert.equal(getSaved(), null);
  assert.equal(getExpired(), 1);
});
