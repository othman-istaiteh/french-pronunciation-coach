"""The few parts of ONNX Runtime for Python that the app and piper-tts use, on top of the one for Android (Java)."""

import numpy as np
from ai.onnxruntime import OnnxTensor, OrtEnvironment, OrtSession
from java import jarray, jfloat, jlong
from java.nio import FloatBuffer, LongBuffer
from java.util import HashMap

_KINDS = {"float32": (jfloat, FloatBuffer), "int64": (jlong, LongBuffer)}
_environment = OrtEnvironment.getEnvironment()
_environment.setTelemetry(False)


class SessionOptions:
    intra_op_num_threads = 2


class RunOptions:
    """Only named in piper-tts, for graphics cards."""


class InferenceSession:
    def __init__(self, path, sess_options=None, providers=None):
        options = OrtSession.SessionOptions()
        options.setIntraOpNumThreads((sess_options or SessionOptions()).intra_op_num_threads)
        self._session = _environment.createSession(str(path), options)

    def get_providers(self):
        return ["CPUExecutionProvider"]

    def run(self, output_names, inputs):
        """All outputs, as arrays of 32-bit floats."""
        tensors, result = HashMap(), None
        try:
            for name, array in inputs.items():
                kind, buffer = _KINDS[array.dtype.name]
                values = buffer.wrap(jarray(kind)(array.ravel()))
                tensors.put(name, OnnxTensor.createTensor(_environment, values, jarray(jlong)(array.shape)))
            result = self._session.run(tensors)
            return [_read(result.get(i)) for i in range(result.size())]
        finally:  # this memory is not Java's, so nobody else gives it back
            for tensor in [*tensors.values(), *([result] if result else [])]:
                tensor.close()


def _read(tensor):
    values = tensor.getFloatBuffer()
    copy = jarray(jfloat)(values.remaining())
    values.get(copy)
    return np.array(copy, dtype=np.float32).reshape(list(tensor.getInfo().getShape()))
