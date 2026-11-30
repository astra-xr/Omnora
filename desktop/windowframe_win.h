#pragma once

class QQuickWindow;
class QWindow;

bool installWindowFrame(QQuickWindow &window);
bool verifyWindowFrame(QQuickWindow &window);
void toggleNativeMaximize(QWindow &window);
