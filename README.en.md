<div align="center">

<img src="app/pages/icon.png" width="96" alt="">

# order-to-label

**Stop copying addresses from Shopify to Correos.**<br>
Free, for small shops in Spain. Two clicks and the label is ready, with your own Correos contract, and the tracking code is already in Shopify.

[![Tests](https://github.com/martin-rosende/order-to-label/actions/workflows/ci.yml/badge.svg)](https://github.com/martin-rosende/order-to-label/actions/workflows/ci.yml)
![Python 3.9 or newer](https://img.shields.io/badge/Python-3.9%2B-2563EB)
![No Python packages](https://img.shields.io/badge/Python_packages-none-15803D)
[![MIT license](https://img.shields.io/badge/license-MIT-334155)](LICENSE)

https://github.com/user-attachments/assets/7d513df9-169d-410c-bd22-47bd2f4f2f67

The video is in Spanish.

[Español](README.md)

</div>

## Why it exists

Preparing a Shopify shipment with Correos by hand means copying the address box by box, making the label and going back to Shopify to paste the tracking code. One wrong digit in the postcode can send the parcel to another city.

order-to-label does those steps for you and, before you pay, checks that the postcode and the province match. It started in the online shop of a small clothing brand, which repeated that work for every order.

## What about the official Correos app?

It exists, it is free and it also uses your contract: [Correos Ecommerce](https://apps.shopify.com/correos-ecommerce). If you have no contract, look at Shopify Shipping, Sendcloud or Packlink. **If one of them works well for you, stay with it.**

This one is for people who want something small that does one job, shows every address before you pay, and sends customer data to nobody but Shopify and Correos.

## Try it in one minute

**On a Mac with an Apple chip** (M1 or newer, macOS 13 or newer), [download the app](https://github.com/martin-rosende/order-to-label/releases/latest/download/order-to-label-mac.zip) and unzip it. You need nothing else. The first time, the Mac warns you because the app is not signed with an Apple account: close the warning, go to System Settings, Privacy & Security, and press **Open Anyway**. The introduction takes you to the demo.

**On Windows, Linux or another Mac,** you only need [Python](https://www.python.org/downloads/) 3.9 or newer. Press the green **Code** button, then **Download ZIP**, and unzip it. Open Terminal (or Command Prompt on Windows) in that folder and run:

```
python3 order_to_label.py --demo
```

On Windows, write `py` instead of `python3`.

Nothing in the demo is real and it needs no account or keys, so you can try everything. It has seven made-up orders with real problems: a province that does not match its postcode, a street with no number, customs, and a shipment that Correos never answers.

![The short intro, then fixing an address and making a label in the demo](docs/demo.gif)

## What it does for you

| | |
|---|---|
| **No more copying** | Your paid orders are already there, with the name, the address and the weight filled in. |
| **Finds the mistake before you pay** | The first two digits of a Spanish postcode are the province. If they do not match the order, you see it, and one click fixes the province when the city agrees with the postcode. |
| **One label or all of them** | You see what will be sent and choose which ones. All the labels open in one file, ready to print. |
| **Lets you change your mind** | Cancel a label with one button. Correos cancels the shipment, Shopify removes the code and the order comes back to the list. |
| **Helps you pack** | It shows the items, the order note and the shipping the customer chose. |
| **Tells the customer** | The tracking code goes to Shopify, and Shopify can send the email. |

It looks for new orders by itself. If you correct a weight, it remembers it for the next order with the same product and quantity. It is available in Spanish and English, and it has a dark mode.

> **Status: version 1.0, just released.** On 24 December 2026 it made its first real Correos labels, for test orders. The label, the tracking code in Shopify and the email all worked, and then the shipments were cancelled. Check your first labels carefully.

## It never pays twice by itself

This is the hard part. If Correos gets the request and the answer is lost, did you pay or not? Each order has one small record on disk. It is written before Correos is asked, and it only moves forward.

```mermaid
stateDiagram-v2
    [*] --> sending: the record is saved, then Correos is asked
    sending --> created: Correos gives a tracking code
    created --> labelled: the PDF is saved
    labelled --> done: Shopify has the code
    sending --> [*]: Correos rejects the data, or you looked and it is not there
```

- If the answer is lost, the order is **blocked** until you look in your Correos account.
- If the program closes in the middle, it continues from the last step and never repeats the payment.
- If the order or the address changed in Shopify, it stops or tells you.
- An old browser tab cannot ship an order again.
- Cancelling works the same way: if Correos does not answer, the label is blocked until you finish.

To check it, [a simulation](tests/simulate.py) uses the app at random while answers get lost, the program crashes, the disk fills up and the user double-clicks. In 160,000 actions no order had two paid shipments and no tracking code was lost. A shorter run of it is part of every push.

## Your keys and your customers' data

- **There is no server in the middle and no tracking.** The app talks to Shopify, Correos and, the first time, to nodejs.org and npm to download Shopify's official tool.
- **Your keys stay on your computer**, in `~/.order-to-label/.env`, outside this folder. On Mac and Linux only your user can read them.
- **Other websites cannot use it.** It answers only on your computer, and the page has a new key each time.
- **It asks for two permissions:** read orders, and add shipments to them. It cannot change products, prices or customers.
- **Old labels are deleted** when you open the app, 30 days after the order is finished.

More in [SECURITY.md](SECURITY.md).

## Use it with your shop

You need a Shopify shop, on any plan, and a Correos contract with API access. If you are not sure whether you have it, ask Correos.

1. **Open it.** Open the Mac app or, if you downloaded the code, double-click `Abrir order-to-label.command` on a Mac or `Abrir order-to-label.bat` on Windows. On Linux, run `python3 order_to_label.py`.
2. **Connect your shop.** Type your website and approve access in Shopify. There is no Shopify app to create.
3. **Paste your Correos keys** and contract numbers. Check the sender, because it goes on the labels.

You only do this once. After that, your paid orders are there each time you open it.

## Limits

- Mainland Spain and the Balearic Islands. Orders for the Canary Islands, Ceuta, Melilla and other countries are stopped.
- One parcel per order, up to 30 kg, and up to 50 labels in one file.
- Use it on one computer. Two computers do not share their records.
- It does not check that the street exists, or that the city matches the postcode.
- **Windows is a beta.** The tests run there on every push, but nobody has used the app by hand yet. If you try it, share the result in an issue.
- You can cancel a label from the app for 30 days, and only if Correos does not have the parcel yet. If you have just made it, you may have to wait a few minutes.

## Help and suggestions

If something fails, you have a question or something is missing, [open an issue](https://github.com/martin-rosende/order-to-label/issues). A free GitHub account is enough, and you do not need to know how to code. If it is a bug, explain what you did and what happened. Never include keys or customer data.

## The code

Only Python's standard library, plain HTML and JavaScript, and a small Swift window for the Mac. To connect a real shop, the setup downloads Shopify's official tool.

| | |
|---|---|
| `order_to_label.py` | Starts the program |
| `app/shipping.py` | Ships or cancels one order, step by step, and never pays twice |
| `app/address.py` | Splits and checks addresses |
| `app/shopify.py`, `app/correos.py` | Talk to each service |
| `app/server.py`, `app/net.py` | The local web server, and safe calls to other servers |
| `app/desk.py`, `app/setup.py`, `app/demo.py` | The main screen, the first setup and the made-up orders |
| `app/pages/` | The screens |
| `mac/` | The Mac app |
| `tests/` | `python3 -m unittest`, with no outside network, and the simulation |

<details>
<summary><b>Build the Mac app</b></summary>

With [uv](https://docs.astral.sh/uv) and Apple's command line tools (`xcode-select --install`), run `./mac/build.sh`. It makes `dist/order-to-label.app` and a zip for the same kind of Mac you build on, with macOS 13 or newer. It needs no Python to run.

The app is not signed with an Apple account, so on another Mac you must allow it once in System Settings, Privacy & Security. When you open a label, the app makes a copy for Preview and deletes it when you close the app.

</details>

---

Made by [Martin Rosende](https://github.com/martin-rosende), with help from AI (Claude wrote most of the code, Codex and Gemini reviewed it). Not affiliated with Correos or Shopify. MIT license. The Archivo font has [its own license](app/pages/archivo-LICENSE.txt).
