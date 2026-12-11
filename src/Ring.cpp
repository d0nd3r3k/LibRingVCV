#include <rack.hpp>
#include "RingReceiver.hpp"

using namespace rack;

Plugin* pluginInstance;

struct Ring : Module {
    enum OutputId { X, Y, Z, TOUCH, OUTPUTS_LEN };
    enum LightId { STREAM_LIGHT, LIGHTS_LEN };

    RingReceiver receiver;
    float smoothed[3] = {};

    Ring() {
        config(0, 0, OUTPUTS_LEN, LIGHTS_LEN);
        configOutput(X, "X acceleration");
        configOutput(Y, "Y acceleration");
        configOutput(Z, "Z acceleration");
        configOutput(TOUCH, "Touch gate");
        configLight(STREAM_LIGHT, "Receiving ring data");
    }

    void process(const ProcessArgs& args) override {
        const RingFrame reading = receiver.read();
        const float smoothing = std::min(args.sampleTime / 0.03f, 1.f);
        for (int axis = X; axis <= Z; ++axis) {
            const float target = clamp(reading.axes[axis] * 0.0025f, -5.f, 5.f);
            smoothed[axis] = reading.active
                ? smoothed[axis] + (target - smoothed[axis]) * smoothing
                : 0.f;
            outputs[axis].setVoltage(smoothed[axis]);
        }
        outputs[TOUCH].setVoltage(reading.active && reading.touch ? 10.f : 0.f);
        lights[STREAM_LIGHT].setBrightness(reading.active ? 1.f : 0.f);
    }
};

struct RingWidget : ModuleWidget {
    RingWidget(Ring* module) {
        setModule(module);
        setPanel(createPanel(asset::plugin(pluginInstance, "res/Ring.svg")));

        addChild(createWidget<ScrewSilver>(Vec(0, 0)));
        addChild(createWidget<ScrewSilver>(Vec(105, 0)));
        addChild(createWidget<ScrewSilver>(Vec(0, 365)));
        addChild(createWidget<ScrewSilver>(Vec(105, 365)));

        addChild(createLightCentered<SmallLight<GreenLight>>(Vec(60, 90), module, Ring::STREAM_LIGHT));
        addOutput(createOutputCentered<PJ301MPort>(Vec(60, 146), module, Ring::X));
        addOutput(createOutputCentered<PJ301MPort>(Vec(60, 202), module, Ring::Y));
        addOutput(createOutputCentered<PJ301MPort>(Vec(60, 258), module, Ring::Z));
        addOutput(createOutputCentered<PJ301MPort>(Vec(60, 328), module, Ring::TOUCH));
    }
};

void init(Plugin* plugin) {
    pluginInstance = plugin;
    plugin->addModel(createModel<Ring, RingWidget>("Ring"));
}
