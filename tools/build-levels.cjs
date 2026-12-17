const fs = require('node:fs');
const path = require('node:path');
const args = process.argv.slice(2);
const check = args.includes('--check');
const positional = args.filter(x => x !== '--check');
const source = positional[0] || path.resolve(process.cwd(), '../../mcgame-data/build/character_constants.json');
const output = path.resolve(process.cwd(), 'Data/LevelCatalog.json');
const input = JSON.parse(fs.readFileSync(source, 'utf8'));
const data = {
  character: input.PLAYER_LEVEL_EXP,
  characterRebirth: input.PLAYER_RELEVEL_EXP,
  pet: input.PET_LEVEL_EXP
};
if (input.PET_RELEVEL_EXP !== undefined) data.petRebirth = input.PET_RELEVEL_EXP;
for (const [key, values] of Object.entries(data)) {
  if (!Array.isArray(values) || values.length === 0 || values.some((n, i) => !Number.isSafeInteger(n) || n < 0 || (i && n <= values[i - 1])))
    throw new TypeError(`Invalid or empty level thresholds: ${key}`);
}
const text = JSON.stringify(data, null, 2) + '\n';
if (check) {
  if (!fs.existsSync(output) || fs.readFileSync(output, 'utf8') !== text) process.exitCode = 1;
} else fs.writeFileSync(output, text);
