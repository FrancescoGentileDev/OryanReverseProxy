// Test nativo (PC) del builder: rigenera i frame catturati usando i loro r1/r2.
// g++ -std=c++17 -I.. frame_test.cpp -o frame_test && ./frame_test
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>
#include "../oryan.h"

static std::vector<uint8_t> unhex(const std::string &h) {
  std::vector<uint8_t> b;
  for (size_t i = 0; i < h.size(); i += 2) b.push_back(std::stoi(h.substr(i, 2), nullptr, 16));
  return b;
}

int main() {
  const char *samples[] = {
      "455d752d283e02565525", "e0f810b43cda02f1f0c1", "051d35d63f6002161547", "385068db6d7a02494861",
      "a8c0d877411c02b9b803", "e0f810e709da02f2f0c0", "c6def634a2d202d8d6b8", "bbd3ebf9d2cb03cdcbb1",
      "233b5343f0340335331a", "b8d0e87454b302cac899", "142c44f4300e032424f6", "d4ec048262cc02e4e4b4",
      "688098f0886103787849", "e7ff17f205e102f9f7c7", "556d85491c6102676547", "758da50c798102878567",
      "acc4dc2399a602bdbc8d", "536b83f66d4d03646334", "5c748cb6b655036d6c3c", "1e364e939b18032f2eff",
      "d5eaf706dfec01", "23383779ba2c02", "1e339068c68502", "0e23306faf2502", "122726d9491b02",
      "fe1370e12d6502", "526b833c26400463616127", "667f979dd9cc04777575b3"};
  int bad = 0, n = 0;
  for (const char *h : samples) {
    auto raw = unhex(h);
    uint8_t op;
    std::vector<uint8_t> args;
    bool ok = oryan::parse_frame(raw, op, args);
    auto again = oryan::build_frame(op, args, raw[3], raw[4]);
    bool same = again == raw;
    n++;
    if (!ok || !same) bad++;
    std::printf("%-24s op=0x%02x nargs=%zu checksum=%s rigenerato=%s\n", h, op, args.size(), ok ? "ok" : "NO",
                same ? "identico" : oryan::hex(again).c_str());
  }
  // frame casuali: devono sempre decodificarsi
  for (int i = 0; i < 100000; i++) {
    uint8_t ch = std::rand() % 3, cmd = std::rand() % 256;
    auto f = oryan::command(ch, cmd);
    uint8_t op;
    std::vector<uint8_t> a;
    if (!oryan::parse_frame(f, op, a) || op != 0x20 || a != std::vector<uint8_t>{ch, 0, cmd} || f.size() != 10) {
      std::printf("ROUNDTRIP FALLITO %s\n", oryan::hex(f).c_str());
      return 1;
    }
  }
  std::printf("\n%d/%d campioni identici, 100000 frame casuali ok\n", n - bad, n);
  return bad ? 1 : 0;
}
