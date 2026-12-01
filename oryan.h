// oryan.h - costruzione dei frame per il gateway BLE Oryan.5180
//
// Formato ricostruito da libapp.so (funzione a 0x2ae27c), identico alla CLI Python:
//   r1, r2 = casuali 1..254           S = r1 + r2
//   L      = 5 + numero argomenti     OP = codice operazione (0x20 = comando)
//   chk    = 0xF0 + L + OP + r1 + r2 + somma(argomenti)          (16 bit)
//   frame  = [S+0xF0, S+L, S+OP, r1, r2, chk_lo, chk_hi, S+arg0, S+arg1, ...]  (mod 256)
// Un comando ha argomenti [canale, 0, comando].
#pragma once

#include <cstdint>
#include <string>
#include <vector>

#ifdef USE_ESP32
#include "esphome/core/helpers.h"
#endif

namespace oryan {

static const uint8_t HEADER = 0xF0;
static const uint8_t OP_COMMAND = 0x20;      // BDISEcom
static const uint8_t OP_FEEDBACK = 0x21;     // BDISEfeed (id, message, estimatedTime)
static const uint8_t OP_CLOCK_READ = 0x12;   // BRTCLcom: usata anche come keep-alive
static const uint8_t OP_CLOCK_REPLY = 0x13;  // BRTCLfeed
static const uint8_t OP_PASSWORD_READ = 0x04;  // BPSWLcom
static const uint8_t OP_HUB_A = 0x62;          // BHUBAcom

// canali radio su questo impianto
static const uint8_t CH_PERGOLA = 0;
static const uint8_t CH_LUCE = 1;
static const uint8_t CH_RGB = 2;

// comandi
static const uint8_t CMD_ON = 0xD0;     // pergola: apri
static const uint8_t CMD_OFF = 0xD1;    // pergola: chiudi
static const uint8_t CMD_STOP = 0xD2;
static const uint8_t WHITE = 0xE1, RED = 0xE2, YELLOW = 0xE3, CYAN = 0xE4, PINK = 0xE5;
static const uint8_t GREEN = 0xE6, BLUE = 0xE7, ORANGE = 0xE8, PURPLE = 0xE9;
static const uint8_t FX_COLORS = 0xEA, FX_FLASH = 0xEB, FX_STROBE = 0xEC, FX_FADE = 0xED, FX_SMOOTH = 0xEE;

inline uint8_t random_byte_1_254() {
#ifdef USE_ESP32
  return 1 + (esphome::random_uint32() % 254);
#else
  return 1 + (std::rand() % 254);
#endif
}

// r1/r2 a 0 = casuali (come fa l'app); valori espliciti servono solo ai test
inline std::vector<uint8_t> build_frame(uint8_t op, const std::vector<uint8_t> &args, uint8_t r1 = 0,
                                        uint8_t r2 = 0) {
  if (r1 == 0) r1 = random_byte_1_254();
  if (r2 == 0) r2 = random_byte_1_254();
  const uint32_t s = r1 + r2;
  const uint32_t len = 5 + args.size();
  uint32_t chk = HEADER + len + op + r1 + r2;
  for (uint8_t a : args) chk += a;
  std::vector<uint8_t> f;
  f.reserve(7 + args.size());
  f.push_back((s + HEADER) & 0xFF);
  f.push_back((s + len) & 0xFF);
  f.push_back((s + op) & 0xFF);
  f.push_back(r1);
  f.push_back(r2);
  f.push_back(chk & 0xFF);
  f.push_back((chk >> 8) & 0xFF);
  for (uint8_t a : args) f.push_back((s + a) & 0xFF);
  return f;
}

inline std::vector<uint8_t> command(uint8_t channel, uint8_t cmd) {
  return build_frame(OP_COMMAND, {channel, 0, cmd});
}

// Decodifica un frame (anche le notifiche FFE4). Ritorna false se il checksum non torna.
inline bool parse_frame(const std::vector<uint8_t> &b, uint8_t &op, std::vector<uint8_t> &args) {
  if (b.size() < 7) return false;
  const uint32_t s = b[3] + b[4];
  op = (b[2] - s) & 0xFF;
  const uint8_t len = (b[1] - s) & 0xFF;
  args.clear();
  uint32_t chk = HEADER + len + op + b[3] + b[4];
  for (size_t i = 7; i < b.size(); i++) {
    uint8_t a = (b[i] - s) & 0xFF;
    args.push_back(a);
    chk += a;
  }
  return b[0] == ((s + HEADER) & 0xFF) && len == 5 + args.size() && b[5] == (chk & 0xFF) &&
         b[6] == ((chk >> 8) & 0xFF);
}

inline std::string hex(const std::vector<uint8_t> &b) {
  static const char *d = "0123456789abcdef";
  std::string out;
  for (uint8_t x : b) {
    out += d[x >> 4];
    out += d[x & 0xF];
  }
  return out;
}

// Scene RGB: sequenze di colori a passo fisso
static const std::vector<uint8_t> SCENE_NATALE = {RED, GREEN, RED, GREEN, WHITE};
static const std::vector<uint8_t> SCENE_FONTANA = {BLUE, CYAN, WHITE, CYAN, BLUE, PURPLE};
static const std::vector<uint8_t> SCENE_TRAMONTO = {ORANGE, PINK, PURPLE, PINK};
static const std::vector<uint8_t> PARTY = {RED, GREEN, BLUE, YELLOW, CYAN, PINK, ORANGE, PURPLE, WHITE};

inline uint8_t color_by_name(const std::string &name) {
  if (name == "Bianco") return WHITE;
  if (name == "Rosso") return RED;
  if (name == "Giallo") return YELLOW;
  if (name == "Ciano") return CYAN;
  if (name == "Rosa") return PINK;
  if (name == "Verde") return GREEN;
  if (name == "Blu") return BLUE;
  if (name == "Arancione") return ORANGE;
  if (name == "Viola") return PURPLE;
  return 0;
}

}  // namespace oryan
