#include "RingReceiver.hpp"

#include <chrono>
#include <cstring>
#include <fcntl.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

namespace {
constexpr char poll[] = "RCV1";
constexpr size_t magicSize = sizeof(poll) - 1;
constexpr uint16_t port = 49174;
constexpr size_t touchOffset = magicSize + 3 * sizeof(int16_t);
constexpr size_t frameSize = touchOffset + 1;

int16_t readAxis(const uint8_t* bytes) {
    const int value = (bytes[0] << 8) | bytes[1];
    return static_cast<int16_t>(value < 32768 ? value : value - 65536);
}
} // namespace

static_assert(sizeof(RingFrame) == sizeof(uint64_t), "Ring frame must fit in one atomic value");
static_assert(ATOMIC_LLONG_LOCK_FREE == 2 && ATOMIC_LONG_LOCK_FREE == 2,
    "RingCV requires lock-free 64-bit atomics");

RingReceiver::RingReceiver() : worker(&RingReceiver::run, this) {}

RingReceiver::~RingReceiver() {
    stopping.store(true, std::memory_order_relaxed);
    worker.join();
}

RingFrame RingReceiver::read() const {
    const uint64_t packed = frame.load(std::memory_order_relaxed);
    RingFrame reading;
    std::memcpy(&reading, &packed, sizeof(reading));
    return reading;
}

void RingReceiver::setRingName(const std::string& name) {
    std::lock_guard<std::mutex> lock(nameMutex);
    ringName = name.substr(0, 100);
    frame.store(0, std::memory_order_relaxed);
}

std::string RingReceiver::getRingName() const {
    std::lock_guard<std::mutex> lock(nameMutex);
    return ringName;
}

void RingReceiver::run() {
    using Clock = std::chrono::steady_clock;
    const int fd = socket(AF_INET, SOCK_DGRAM, 0);
    if (fd < 0)
        return;

    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = htons(port);
    if (fcntl(fd, F_SETFL, O_NONBLOCK) < 0 ||
            connect(fd, reinterpret_cast<const sockaddr*>(&address), sizeof(address)) < 0) {
        close(fd);
        return;
    }

    auto lastFrame = Clock::now();
    while (!stopping.load(std::memory_order_relaxed)) {
        const std::string name = getRingName();
        const std::string request = name.empty() ? std::string(poll) : "RCV2" + name;
        // Drain queued replies before requesting the next sample.
        for (int reply = 0; reply < 8; ++reply) {
            uint8_t bytes[frameSize + 101];
            const auto size = recv(fd, bytes, sizeof(bytes), 0);
            if (size < 0)
                break;
            const size_t offset = request.size();
            if (size != static_cast<ssize_t>(offset + 7) ||
                    std::memcmp(bytes, request.data(), offset) != 0 || bytes[offset + 6] > 1)
                continue;

            const uint8_t* axes = bytes + offset;
            const RingFrame reading{{readAxis(axes), readAxis(axes + 2), readAxis(axes + 4)},
                bytes[offset + 6], 1};
            uint64_t packed;
            std::memcpy(&packed, &reading, sizeof(packed));
            {
                std::lock_guard<std::mutex> lock(nameMutex);
                if (name != ringName)
                    continue;
                frame.store(packed, std::memory_order_relaxed);
            }
            lastFrame = Clock::now();
        }
        if (Clock::now() - lastFrame > std::chrono::milliseconds(250))
            frame.store(0, std::memory_order_relaxed);

        send(fd, request.data(), request.size(), 0);
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }
    close(fd);
}
