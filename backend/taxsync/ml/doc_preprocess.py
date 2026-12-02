"""CNN preprocessing layer (contrast stretch + unsharp mask) - SAME code as in the Colab training notebook.
It is a custom layer, so it must be registered (this module imported) BEFORE the .keras model is loaded.
classifier.py does that for you.
"""
import keras
import numpy as np
import tensorflow as tf


def gaussian_kernel(size=5, sigma=1.0):
    ax = np.arange(size) - size // 2
    g = np.exp(-(ax ** 2) / (2 * sigma ** 2))
    k = np.outer(g, g)
    return (k / k.sum()).astype("float32")


@keras.saving.register_keras_serializable(package="taxsync")
class DocPreprocess(keras.layers.Layer):
    """mode: 'none' | 'sharpen' | 'sharpen_contrast'. Input/output: RGB float 0-255."""

    def __init__(self, mode="sharpen_contrast", amount=0.8, sigma=1.0, **kw):
        super().__init__(**kw)
        self.mode, self.amount, self.sigma = mode, float(amount), float(sigma)
        g = gaussian_kernel(5, self.sigma)
        delta = np.zeros_like(g); delta[2, 2] = 1.0
        k = (1 + self.amount) * delta - self.amount * g
        self.kernel = tf.constant(np.repeat(k[:, :, None, None], 3, axis=2))

    def _contrast(self, x):
        gray = tf.reduce_mean(x, axis=-1, keepdims=True)
        small = tf.image.resize(gray, (128, 128), antialias=False)
        flat = tf.sort(tf.reshape(small, (tf.shape(x)[0], -1)), axis=-1)
        n = tf.shape(flat)[1]
        lo = tf.gather(flat, tf.cast(tf.cast(n, tf.float32) * 0.01, tf.int32), axis=1)
        hi = tf.gather(flat, tf.cast(tf.cast(n, tf.float32) * 0.99, tf.int32), axis=1)
        lo, hi = lo[:, None, None, None], hi[:, None, None, None]
        rng = tf.maximum(hi - lo, 170.0)
        lo = hi - rng
        return tf.clip_by_value((x - lo) / rng * 255.0, 0.0, 255.0)

    def call(self, x):
        x = tf.cast(x, tf.float32)
        if self.mode == "none":
            return x
        if self.mode == "sharpen_contrast":
            x = self._contrast(x)
        x = tf.nn.depthwise_conv2d(tf.pad(x, [[0, 0], [2, 2], [2, 2], [0, 0]], mode="SYMMETRIC"),
                                   self.kernel, strides=[1, 1, 1, 1], padding="VALID")
        return tf.clip_by_value(x, 0.0, 255.0)

    def get_config(self):
        return {**super().get_config(), "mode": self.mode, "amount": self.amount, "sigma": self.sigma}
