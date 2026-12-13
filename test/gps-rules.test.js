import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const data = JSON.parse(readFileSync(new URL('../shortcut/gps_rules.json', import.meta.url), 'utf8'));

/** Fills in each {part}, as shortcut/build_gps.py does. */
function expand(pattern) {
  const filled = pattern.replace(/\{([a-z_]+)\}/g, (_, name) => data.parts[name]);
  return filled === pattern ? pattern : expand(filled);
}

// Shortcuts' replace uses ICU regex, where $1 works as in JavaScript.
const rules = data.rules.map((r) => ({ ...r, re: new RegExp(expand(r.find), 'i'), to: expand(r.replace) }));
const responses = Object.fromEntries(
  ['place', 'search'].map((k) => [k, { prefix: expand(data.responses[k].prefix), re: new RegExp(expand(data.responses[k].find), 'i'), to: data.responses[k].replace }]),
);
const COORDS = new RegExp(data.coordinates);

/** What the shortcut does on the phone, minus the network: every rule in turn. */
function applyRules(url) {
  return rules.reduce((text, r) => text.replace(r.re, r.to), url);
}

for (const rule of rules) {
  test(`rule "${rule.name}" converts its example`, () => {
    const [input, expected] = rule.example;
    assert.equal(applyRules(input), expected);
  });
}

test('links never fall through to a name or address for Apple Maps', () => {
  for (const url of [
    'https://maps.google.com/?q=Some+Cafe,+RS+Puram,+Coimbatore&ftid=0x3ba8:0xabc&entry=gps',
    'https://www.google.com/maps/place/Some+Cafe/data=!4m2!3m1!1s0x3ba8:0xabc',
    'https://www.google.com/maps/search/coffee',
  ]) {
    const out = applyRules(url);
    assert.ok(COORDS.test(out) || out.startsWith(responses.place.prefix) || out.startsWith(responses.search.prefix), `${url} -> ${out}`);
  }
});

test('a vague search returning only a city centre is rejected', () => {
  const body = `)]}'\n[["x",[null,null,[null,null,10.9973691,76.9588876],"Coimbatore, Tamil Nadu"]]]`;
  assert.equal(COORDS.test(body.replace(responses.search.re, responses.search.to)), false);
});

// Live checks against Google: run with LIVE=1 (needs network).
const live = process.env.LIVE ? test : test.skip;
const cases = [
  ['https://maps.google.com/?q=Marina+Beach,+Chennai&ftid=0x3a52689bb60132bb:0x549cf8edf62b60a&entry=gps', '13.0499526,80.2824026'],
  ['https://maps.google.com/?cid=381063856029611530', '13.0499526,80.2824026'],
  ['https://www.google.com/maps/place/Brookefields+Mall/data=!4m2!3m1!1s0x3ba859015dcbbe93:0x48ced40a587ca58e', '11.0092555,76.95905549999999'],
  ['https://maps.google.com/?q=Brookefields+Mall,+Dr+Krishnasamy+Mudaliyar+Rd,+Brookefields,+Coimbatore,+Tamil+Nadu+641001&entry=gps', '11.0092555,76.95905549999999'],
];
for (const [url, expected] of cases) {
  live(`live lookup: ${url}`, async () => {
    let out = applyRules(url);
    for (const r of Object.values(responses)) {
      if (out.startsWith(r.prefix)) out = (await (await fetch(out)).text()).replace(r.re, r.to);
    }
    assert.equal(out, expected);
  });
}
