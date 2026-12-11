#pragma once

#include <atomic>
#include <cstdint>
#include <thread>

struct RingFrame {
    int16_t axes[3];
    uint8_t touch;
    uint8_t active;
};

class RingReceiver {
public:
    RingReceiver();
    ~RingReceiver();

    RingFrame read() const;

private:
    void run();

    std::atomic<uint64_t> frame{0};
    std::atomic<bool> stopping{false};
    std::thread worker;
};
