// English wording of rules-ar.js, used when the interface language is English. Same shape and order; the Arabic file
// stays the source. General rules only: nothing here names a hospital.
'use strict';
if (window.MGLang && window.MGLang.get() === 'en') window.RULES_AR = {
  appliesTo: 'medgas-architect 4.1',
  intro: 'Marking the drawing is not needed: upload it as you received it, and the app reads it and asks you. If you want to mark the equipment yourself before loading it, these are the rules:',
  rules: [
    ['A DXF file', 'Save the drawing as DXF. Your original file is never changed.', 'hospital.dxf', 'hospital.dwg'],
    ['Each floor in its own place', 'Draw each floor in its own area of the sheet, with its title.', 'floors side by side', 'floors on top of each other'],
    ['An outlet = a block on a gas layer', 'Each terminal unit is a block on a gas layer. Its gases are read from the block name or from the labels written inside the block (O2, MA4, VAC).', 'bhu 6 gases with O2 MA4 VAC inside', 'lines drawn by hand'],
    ['A valve box = a block named AVSU', 'A block on a gas layer whose name contains AVSU or VALVE BOX.', 'AVSU 3 GASES', 'a rectangle with no name'],
    ['The riser = small circles', 'One circle per gas (radius 15 cm or less) on the gas layers, on every floor the riser serves.', 'circles on every floor', 'circles on one floor only'],
    ['The source = plant blocks', 'Place the plant blocks (manifold, tank, pump, compressor) on the source floor.', 'plant blocks in the basement', 'nothing marks the source'],
    ['One closed polyline per valve group', 'On layer MG-ZONE draw one closed polyline around the group\'s outlets and its box, and write the group\'s name inside it.', 'one closed polyline, one box, one name', 'an open polyline, or two boxes in it'],
    ['Every room name written inside the room', 'Pipes are kept out of toilets, waste rooms, lifts and the like; the app knows them by their names.', 'TOILET written inside the room', 'a room with no name'],
    ['Operating theatre: role and specialty', 'Write each pendant\'s role in its block name, and the theatre\'s specialty in the room name.', 'SURGEON PENDANT · ORTHOPAEDIC OT', 'PENDANT only'],
    ['Drawing unit and bed count', 'You choose the unit yourself in every project. The bed count sets the main line diameter.', 'mm · 240 beds', 'a guessed unit'],
  ],
  template: 'A DXF file in millimetres with the engineer\'s own blocks (outlets, AVSU boxes, plant) on their layers and at their size, plus an example MG-ZONE polyline and riser row. Copy a block from it into the hospital drawing. Under each block it says which gases the app reads from it, and which are assumptions the engineer must confirm.',
  consequence: 'On a marked drawing, what breaks these rules is not guessed: the check lists it as an item to fix or to confirm.',
  detailsTitle: 'Details and assumptions (for those who want them)',
  details: [
    'A gas layer: its name contains a gas name as a word of its own (O2, VAC PIPE), or GAZ or MED GAS, or starts with MG-.',
    'Known outlet block names: BHU, OUTLET, PENDANT, BRIDGE, COLUMN, MODULE. A block with an unknown name is read as an outlet if it has gas labels inside.',
    'The number in a unit\'s name (6 GASES) is its outlet count, not its gas count. The gases are taken from the labels inside the block.',
    'If two polylines overlap, a box in the overlap belongs to the group whose name is written beside it.',
    'Basins are drawn as blocks named with BASIN, SINK, LAVABO or WHB.',
    'Any gas the theatre table needs (such as CO2) needs its own riser circle on that floor.',
    'Vacuum VAC: 22 mm between 5 and 8 m to the first branch. AGSS starts at 22 mm. Surgical air SA7 starts at 15 mm.',
    'N2O: 12 mm up to two theatres, 15 from 3 theatres, 22 from 4, 28 from 10, 35 from 30.',
    'Main line: the sections carrying every outlet of that gas. Above 200 beds: oxygen and medical air between 42 and 54 mm.',
  ],
  bedsHint: 'Sets the main line diameter: above 200 beds = 42 to 54 mm. Left empty, the main line diameter is not checked.',
  stage3: {
    title: 'Conditions for drawing in the edit file',
    intro: 'Routes are lines on layer MG-ROUTE: the current routes appear cyan, what you draw now is magenta. Everything else is locked. Four conditions:',
    rules: [
      ['Draw on MG-ROUTE only', 'The file opens with it as the current layer. Colour and width come from the layer: do not change them.', 'a magenta line on MG-ROUTE', 'a line on layer 0'],
      ['Straight lines only', 'Line or Polyline. Diagonals are allowed.', 'Line', 'an arc or a fillet'],
      ['The end touches what it joins', 'A line ends on: another line\'s end, any point of a line, an outlet, a box, or the riser. A gap under 10 cm is closed by the app.', 'the end on the line', 'two lines crossing in the middle = a crossing, not a joint'],
      ['Each outlet from its own zone box, no loops', 'Do not move or delete the locked marks (outlets, boxes, riser, source).', 'a tree starting at the riser', 'a closed loop, or an outlet fed from another box'],
    ],
    allowed: 'Allowed: changing any route (erase the old one and draw the new), and one line feeding an outlet and going on to the next. The red TODO circles are outlets not yet connected.',
    after: 'After drawing: Save as DXF in the same place without moving the drawing, then press “Recalculate”. The app does not change your routes.',
    checklist: 'I have read the four conditions',
  },
};
