Abstract Security for Microsoft Sentinel
========================================

This solution includes material derived from Microsoft Azure Sentinel content.

native-vendors.json, vendor "okta":
  The Data Collection Rule transformation that maps an Okta System Log record into the
  OktaV2_CL table, and the OktaV2_CL table schema, are copied unchanged from Microsoft's
  "Okta Single Sign-On" solution in the Azure/Azure-Sentinel repository, at commit
  f6cc4352c34b84d781735967808cfc953376e7f2:
    Solutions/Okta Single Sign-On/Data Connectors/OktaNativePollerConnectorV2/OktaSSOv2_DCR.json
    Solutions/Okta Single Sign-On/Data Connectors/OktaNativePollerConnectorV2/OktaSSOv2_Tables.json
  Abstract added a prefix that selects Okta events from the Abstract stream and unpacks
  event.original into the columns of Microsoft's input stream, and pointed Microsoft's one
  reference to `source` at that prefix.

That material is licensed under the MIT License:

    MIT License

    Copyright (c) Microsoft Corporation. All rights reserved.

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE
