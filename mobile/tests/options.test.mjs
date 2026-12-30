import test from 'node:test';
import assert from 'node:assert/strict';
import { pageOf } from '../src/services/options.ts';
import { translate } from '../src/services/language.ts';

test('exact, prefix, substring and original selection value', () => {
  const options = ['Xfes','Fes Sud','Fès'];
  assert.deepEqual(pageOf(options, ' FES ', 0).items, ['Fès','Fes Sud','Xfes']);
  assert.deepEqual(pageOf(options, 'فاس', 0).items, ['Fès']);
  assert.equal(pageOf(options, 'fez', 0, false).items.length, 0);
});

test('533 options reachable in bounded pages', () => {
  const options = Array.from({length:533}, (_, i) => 'a'+i);
  assert.equal(pageOf(options,'a',0).remaining,527);
  assert.deepEqual(Array.from({length:89}, (_, i) => pageOf(options,'a',i).items).flat(), options);
});

test('translations and fallback', () => {
  assert.equal(translate('fr','more',3),'Voir plus (3)');
  assert.equal(translate('ar','map'),'الخريطة');
  assert.equal(translate('en','map'),'Map');
  assert.equal(translate('ar','unknown'),'unknown');
});

import { verified } from '../src/services/photos.ts';
test('synthetic photo metadata requires a matching reviewed file and place', () => {
  const fixture = {placeId:7, source:'https://commons.wikimedia.org/wiki/File:Fixture.jpg',
    image:'https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Fixture.jpg/640px-Fixture.jpg',
    author:'test', reviewer:'test', reviewedAt:'2020-01-01', license:'CC BY 4.0'};
  assert.equal(verified(7, fixture), true);
  assert.equal(verified(8, fixture), false);
  assert.equal(verified(7, {...fixture, author:''}), false);
  assert.equal(verified(7, {...fixture, image:'broken'}), false);
  assert.equal(verified(7), false);
});

test('localized validation, OSM and Arabic interface', () => {
  assert.equal(translate('en','Saisissez une adresse email valide.'),'Enter a valid email address.');
  assert.equal(translate('ar','fee'),'الدخول مقابل رسوم');
  assert.equal(translate('en','wheelchair'),'Wheelchair access');
  assert.equal(translate('ar','yes'),'نعم');
});

test('photo rejects impossible days and credentialed links', () => {
  const sample = {placeId:7, source:'https://commons.wikimedia.org/wiki/File:Fixture.jpg',
    image:'https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Fixture.jpg/640px-Fixture.jpg',
    author:'test', reviewer:'test', reviewedAt:'2020-02-31', license:'CC BY 4.0'};
  assert.equal(verified(7, sample), false);
  assert.equal(verified(7, {...sample, reviewedAt:'2020-01-01',
    image:sample.image.replace('https://','https://test@')}), false);
});

import { approved } from '../src/services/photos.ts';
test('Majorelle attribution is linked to the catalogue ID', () => {
  assert.ok(verified(47, approved[47]));
  assert.equal(approved[47].license, 'CC0 1.0');
  assert.equal(verified(46, approved[47]), false);
});

test('refreshed lists and negative pages keep visible choices', () => {
  assert.deepEqual(pageOf(['Rabat'],'',20).items, ['Rabat']);
  assert.deepEqual(pageOf(['Rabat'],'',-1).items, ['Rabat']);
});

test('localized navigation and fallbacks keep proper names', () => {
  for (const lang of ['en','ar']) {
    for (const key of ['appearance','dark','index','explore','map','recommendations','trip','login','guides']) {
      assert.notEqual(translate(lang,key), key);
    }
    assert.equal(translate(lang,'Jardin Majorelle'), 'Jardin Majorelle');
  }
});

test('Arabic commune aliases only affect ranking and preserve the original request label', () => {
  const aliases = {'Aït Test': ['آيت اختبار'], 'Autre': ['آيت اختبار']};
  assert.deepEqual(pageOf(['Autre','Aït Test'],'آيت اختبار',0,true, aliases).items, ['Autre','Aït Test']);
  assert.deepEqual(pageOf(['Aït Test'],'ait',0,true, aliases).items,['Aït Test']);
});

test('all literal UI translation IDs resolve in French, English and Arabic', async () => {
  const { readdir, readFile } = await import('node:fs/promises');
  for (const base of ['app','src/ui']) {
    for (const file of await readdir(base, {recursive:true})) {
      if (!file.endsWith('.tsx')) continue;
      const source = await readFile(base+'/'+file,'utf8');
      for (const [,key] of source.matchAll(/\bt\(['"]([a-zA-Z0-9:]+)['"]/g)) {
        for (const code of ['fr','en','ar']) {
          assert.notEqual(translate(code,key), key, file+' · '+code+' · '+key);
        }
      }
    }
  }
});
