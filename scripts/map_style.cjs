const { layers, LIGHT } = require("@protomaps/basemaps");
const origin = new URL(process.argv[2]).origin;
const base = origin + "/tiles";
const style = {
  version: 8,
  name: "Kerala Light",
  center: [76.22, 10.525],
  zoom: 10,
  sources: {
    protomaps: {
      type: "vector",
      tiles: [base + "/kerala/{z}/{x}/{y}.mvt"],
      minzoom: 0,
      maxzoom: 15,
      bounds: [74.8, 8.1, 77.5, 12.81],
      attribution:
        '<a href="https://protomaps.com">Protomaps</a> © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
    },
  },
  glyphs: base + "/fonts/{fontstack}/{range}.pbf",
  sprite: base + "/sprites/v4/light",
  layers: layers("protomaps", LIGHT, { lang: "en" }),
};
console.log(JSON.stringify(style));
