// oryan_sim.h - solo per il simulatore (piattaforma host): inoltra i frame via UDP
// alla CLI in modalita' "relay", che li scrive sul gateway vero via Bluetooth.
#pragma once

#include <arpa/inet.h>
#include <netdb.h>
#include <sys/socket.h>
#include <unistd.h>

#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace oryan_sim {

inline bool relay(const std::vector<uint8_t> &frame, const std::string &host, int port) {
  if (host.empty() || port <= 0) return false;
  static int sock = -1;
  static sockaddr_storage addr{};
  static socklen_t addr_len = 0;
  static std::string resolved_for;
  if (resolved_for != host) {
    addrinfo hints{};
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_DGRAM;
    addrinfo *res = nullptr;
    if (::getaddrinfo(host.c_str(), std::to_string(port).c_str(), &hints, &res) != 0 || res == nullptr) {
      return false;
    }
    std::memcpy(&addr, res->ai_addr, res->ai_addrlen);
    addr_len = res->ai_addrlen;
    ::freeaddrinfo(res);
    resolved_for = host;
  }
  if (sock < 0) {
    sock = ::socket(AF_INET, SOCK_DGRAM, 0);
    if (sock < 0) return false;
  }
  return ::sendto(sock, frame.data(), frame.size(), 0, reinterpret_cast<sockaddr *>(&addr), addr_len) ==
         static_cast<ssize_t>(frame.size());
}

}  // namespace oryan_sim
