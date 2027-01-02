// BETTER ACCENT v3 by alarykko, from the BLECH Discord, inspired by the TD-3-MO: a step with velocity above 96 is an
// accent and opens the filter through EG INT, DECAY and LEVEL. SHIFT + EG INT, DECAY or LEVEL set the accent values of
// the selected part. It acts on all 16 parts and writes only when an accent starts or ends.
const baseEgInt = new Array(16);
const baseDecay = new Array(16);
const baseLevel = new Array(16);
const egIntAccAmount = new Array(16);
const decayAccAmount = new Array(16);
const levelAccAmount = new Array(16);
const accentSet = new Array(16);
const accentApplied = new Array(16);

const defaultVelocity = 96;
const levelKnobIndex = 0;
const egIntKnobIndex = 4;
const decayKnobIndex = 8;

let shiftPress = 0;

// The normal values are read when an accent starts: patternChange comes before the chosen pattern is loaded.
function startAccent(part){
  baseEgInt[part] = korg.parts[part].egInt;
  baseDecay[part] = korg.parts[part].decay;
  baseLevel[part] = korg.parts[part].level;
  korg.parts[part].egInt = egIntAccAmount[part];
  korg.parts[part].decay = decayAccAmount[part];
  korg.parts[part].level = levelAccAmount[part];
  accentApplied[part] = 1;
}

// A value that is no longer the accent's came from a knob or a new pattern and stays.
function endAccent(part){
  if(accentApplied[part] == 1){
    if(korg.parts[part].egInt == egIntAccAmount[part]) korg.parts[part].egInt = baseEgInt[part];
    if(korg.parts[part].decay == decayAccAmount[part]) korg.parts[part].decay = baseDecay[part];
    if(korg.parts[part].level == levelAccAmount[part]) korg.parts[part].level = baseLevel[part];
    accentApplied[part] = 0;
  }
}

function endAllAccents(){
  for(let part = 0; part < 16; part++) endAccent(part);
}

function holdKnobs(on){
  shiftPress = on;
  korg.knobHold(egIntKnobIndex, on);
  korg.knobHold(decayKnobIndex, on);
  korg.knobHold(levelKnobIndex, on);
}

korg.onEvent("ready", () => {
  korg.display.popups = 0;
});

korg.onEvent("patternChange", () => {
  endAllAccents();
  for(let part = 0; part < 16; part++) accentSet[part] = 0;
});

korg.onEvent("buttonPress", (key) => {
  if(key == 10) holdKnobs(1);
  if(key == 1) endAllAccents();
});

korg.onEvent("buttonRelease", (key) => {
  if(key == 10) holdKnobs(0);
});

korg.onEvent("step", () => {
  for(let part = 0; part < 16; part++){
    if(accentSet[part] == 1){
      const step = korg.read.step(part);
      if(korg.seq.getOn(part, step) == 1 && korg.seq.getVelocity(part, step) > defaultVelocity){
        if(accentApplied[part] == 0) startAccent(part);
      }
      else endAccent(part);
    }
  }
});

korg.onEvent("knob", (index, value) => {
  const part = korg.read.part();
  if(shiftPress == 1 && part < 16 && (index == egIntKnobIndex || index == decayKnobIndex || index == levelKnobIndex)){
    endAccent(part);
    if(accentSet[part] == 0){
      egIntAccAmount[part] = korg.parts[part].egInt;
      decayAccAmount[part] = korg.parts[part].decay;
      levelAccAmount[part] = korg.parts[part].level;
      accentSet[part] = 1;
    }

    korg.display.popup.begin();
    if(index == egIntKnobIndex){
      egIntAccAmount[part] = value < 2 ? -63 : value / 2 - 64;
      korg.display.text("AccentEgInt", 10, 22);
      korg.display.number(egIntAccAmount[part], 10, 32);
    }
    if(index == decayKnobIndex){
      decayAccAmount[part] = value / 2;
      korg.display.text("AccentDecay", 10, 22);
      korg.display.number(decayAccAmount[part], 10, 32);
    }
    if(index == levelKnobIndex){
      levelAccAmount[part] = value / 2;
      korg.display.text("AccentLevel", 10, 22);
      korg.display.number(levelAccAmount[part], 10, 32);
    }
    korg.display.popup.show();
  }
});
