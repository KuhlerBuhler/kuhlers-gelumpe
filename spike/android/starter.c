/* Starts the embedded Python on the calling thread, which becomes its main thread. */
#include <Python.h>
#include <jni.h>

JNIEXPORT jint JNICALL Java_de_kbproductions_gelumpespike_EmulatorService_run(JNIEnv *env, jclass type, jstring home, jstring script) {
    const char *h = (*env)->GetStringUTFChars(env, home, NULL), *s = (*env)->GetStringUTFChars(env, script, NULL);
    PyConfig config;
    PyConfig_InitPythonConfig(&config);
    config.parse_argv = 0;
    PyStatus status = PyConfig_SetBytesString(&config, &config.home, h);
    if (!PyStatus_Exception(status)) status = PyConfig_SetBytesString(&config, &config.run_filename, s);
    if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) return -1;
    return Py_RunMain();
}
