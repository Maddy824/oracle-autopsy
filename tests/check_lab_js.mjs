// Exercise the standalone page's event handlers using Node's built-in VM.
// This is a logic smoke test, not a browser layout or accessibility test.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../docs/lab/index.html", import.meta.url), "utf8");
const payload = html.match(/<script type="application\/json" id="evidence">([\s\S]*?)<\/script>/)[1];
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

class Element {
  constructor() {
    this.children = [];
    this.attrs = {};
    this.handlers = {};
    this.textContent = "";
    this.hidden = false;
    this.disabled = false;
    this.checked = false;
  }
  append(child) { this.children.push(child); }
  replaceChildren() { this.children = []; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  addEventListener(name, fn) { this.handlers[name] = fn; }
  fire(name) { this.handlers[name]({target: this}); }
  click() { assert(!this.disabled); this.fire("click"); }
}

for (const mobile of [true, false]) {
  const elements = new Map([...html.matchAll(/\bid="([^"]+)"/g)].map(m => [m[1], new Element()]));
  const $ = key => {
    assert(elements.has(key), "Unknown element " + key);
    return elements.get(key);
  };
  $("evidence").textContent = payload;
  $("sourcePanel").hidden = true;
  $("caseEvidence").hidden = true;
  const radios = ["principal","future","fees","clean"].map(value => Object.assign(new Element(), {value}));
  const document = {
    getElementById: $,
    createElement: () => new Element(),
    createElementNS: () => new Element(),
    querySelectorAll: () => radios,
    querySelector: () => radios.find(r => r.checked)
  };
  const media = Object.assign(new Element(), {matches: mobile});
  vm.runInNewContext(script, {document, matchMedia: () => media});
  assert.equal($("reported").textContent, "₹10,000");
  assert.equal($("reference").textContent, "₹10,000");
  $("next").click();
  assert.match($("execution").textContent, /BUY 100 shares/);
  $("next").click();
  assert.match($("status").textContent, /bar 11/);
  assert.equal($("reported").textContent, "₹20,000");
  assert.equal($("reference").textContent, "₹10,000");
  $("previous").click();
  assert.equal($("reported").textContent, "₹10,000");
  $("end").click();
  assert.equal($("reported").textContent, "₹1,60,000");
  assert.equal($("reference").textContent, "₹10,000");
  $("reveal").click();
  assert.equal($("sourcePanel").hidden, false);
  assert.match($("source").textContent, /self.balance \+= self.position_size \* exit_price/);
  $("reveal").click();
  assert.equal($("sourcePanel").hidden, true);
  $("reset").click();
  assert.equal($("bar").value, 0);
  $("bar").value = "11";
  $("bar").fire("input");
  assert.equal($("reported").textContent, "₹20,000");
  assert.equal($("chart").attrs.viewBox, mobile ? "0 0 330 225" : "0 0 520 225");
  for (const [i, answer] of ["fees", "clean", "principal", "future"].entries()) {
    const radio = radios.find(r => r.value === answer);
    $("caseNav").children[i].click();
    assert.equal($("caseEvidence").hidden, true);
    assert.equal($("checkGuess").disabled, true);
    radio.checked = true;
    $("guess").fire("change");
    $("checkGuess").click();
    assert.equal($("guessResult").textContent, "Correct diagnosis.");
    assert.match($("ledgerResult").textContent, i===0 || i===2 ? /FAIL/ : /PASS/);
    assert.match($("temporalResult").textContent, i===3 ? /FAIL/ : /PASS/);
  }
  $("caseNav").children[0].click();
  radios[3].checked = true;
  $("guess").fire("change");
  $("checkGuess").click();
  assert.match($("guessResult").textContent, /Not quite/);
}
console.log("Lab interaction logic passed for both chart modes.");
