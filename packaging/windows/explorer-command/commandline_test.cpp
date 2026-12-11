#include "commandline.h"
int main()
{
    return quoteWindowsArgument(L"") != L"\"\"" ||
           quoteWindowsArgument(L"C:\\a b\\") != L"\"C:\\a b\\\\\"" ||
           quoteWindowsArgument(L"a\"b") != L"\"a\\\"b\"" ||
           quoteWindowsArgument(LR"(C:\中文\file&name.txt)") != LR"("C:\中文\file&name.txt")";
}
