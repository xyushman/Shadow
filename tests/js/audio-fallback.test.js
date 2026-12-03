import test from 'node:test';
import assert from 'node:assert/strict';

// Minimal DOM so audio_handler and mute-manager can be imported in Node.
const appended = [];
const micSelect = {
    innerHTML: '',
    disabled: true,
    options: [],
    appendChild(option) {
        appended.push(option);
        this.options.push(option);
    }
};

globalThis.window = {};
globalThis.document = {
    getElementById: (id) => (id === 'mic-select' ? micSelect : null),
    createElement: () => ({ value: '', textContent: '', selected: false })
};

const calls = { nativeProbe: 0, getUserMedia: 0, enumerateDevices: 0 };
globalThis.fetch = async (url) => {
    if (url === '/api/native-audio') {
        calls.nativeProbe += 1;
        return { json: async () => ({ available: true }) };
    }
    if (url === '/api/native-audio/devices') {
        return {
            json: async () => ({
                devices: [{ index: 0, name: 'Native Mic' }],
                defaultIndex: 0
            })
        };
    }
    throw new Error(`unexpected fetch ${url}`);
};
Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: {
        mediaDevices: {
            getUserMedia: async () => {
                calls.getUserMedia += 1;
                return { getTracks: () => [] };
            },
            enumerateDevices: async () => {
                calls.enumerateDevices += 1;
                return [{ kind: 'audioinput', deviceId: 'mic-a', label: 'USB Mic' }];
            }
        }
    }
});

const audio = await import('../../web/js/audio_handler.js');

test('the native probe fills the dropdown with backend device indices', async () => {
    appended.length = 0;
    micSelect.options = [];
    const ok = await audio.setupMicrophone();

    assert.equal(ok, true);
    assert.equal(audio.isNativeAudioMode(), true);
    assert.equal(appended.length, 1);
    assert.equal(appended[0].value, '0');
});

test('forced browser setup replaces native indices with real deviceIds', async () => {
    appended.length = 0;
    micSelect.options = [];
    calls.getUserMedia = 0;

    const ok = await audio.setupMicrophone(true);

    assert.equal(ok, true);
    assert.equal(audio.isNativeAudioMode(), false);
    assert.equal(appended.length, 1);
    assert.equal(appended[0].value, 'mic-a');
    assert.equal(calls.getUserMedia, 1);
});

test('browser audio is not reported as running before start', () => {
    assert.equal(audio.isAudioProcessingRunning(), false);
});
