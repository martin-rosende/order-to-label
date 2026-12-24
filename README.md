<div align="center">

<img src="app/pages/icon.png" width="96" alt="">

# order-to-label

**From a Shopify order to a Correos label in two clicks.**<br>
A free desk for small shops in Spain. It catches wrong addresses before you pay, makes the label with your own contract, and adds the tracking code to Shopify.

[![Tests](https://github.com/martin-rosende/order-to-label/actions/workflows/ci.yml/badge.svg)](https://github.com/martin-rosende/order-to-label/actions/workflows/ci.yml)
![Python 3.9 or newer](https://img.shields.io/badge/Python-3.9%2B-2563EB)
![No Python packages](https://img.shields.io/badge/Python_packages-none-15803D)
[![MIT license](https://img.shields.io/badge/license-MIT-334155)](LICENSE)

![The short intro, then fixing an address and making a label in the demo](docs/demo.gif)

</div>

## Try it now

You need Python 3.9 or newer. The demo needs nothing else: no install, no keys.

```
python3 order_to_label.py --demo
```

The demo has seven made-up orders. One province does not match its postcode, one street has no number, one needs customs papers, and one shipment gets no answer from Correos.

## What it does

| | |
|---|---|
| **Finds the mistake before you pay** | The first two digits of a Spanish postcode are the province. If they do not match the order, you see it, and one click fixes the province when the city agrees with the postcode. |
| **Fills in everything** | It splits the address the way Correos wants it, and estimates the weight if Shopify has none. If you correct a weight, it remembers it for the next order with the same product and quantity. |
| **Makes one label or all of them** | You see what will be sent before you confirm. All the labels open in one file, ready to print. |
| **Helps you pack** | It shows the items, the note of the order and the shipping the customer chose. |
| **Tells the customer** | The tracking code goes to Shopify, and Shopify can send the email. |

It looks for new orders by itself, speaks Spanish and English, and has a dark mode.

> **Status.** Reading real orders and logging in to Correos work. Making a new real label and adding tracking are written and tested with fake services, but not yet used on a real order.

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

To check it, [a simulation](tests/simulate.py) uses the desk at random while answers get lost, the program crashes, the disk fills up and the user double-clicks. In 160,000 actions no order was paid twice and no tracking code was lost. A shorter run of it is part of every push.

## Your keys and your customers' data

- **There is no server in the middle and no tracking.** The app talks to Shopify, Correos and, the first time, to nodejs.org and npm to download Shopify's official tool.
- **Your keys stay on your computer**, in `~/.order-to-label/.env`, outside this folder. On Mac and Linux only your user can read them.
- **Other websites cannot use it.** It answers only on your computer, and the page has a new key each time.
- **It asks for two permissions:** read orders, and add shipments to them. It cannot change products, prices or customers.
- **Old labels are deleted** when you open the app, 30 days after the order is finished.

More in [SECURITY.md](SECURITY.md).

## Use it with your shop

You need a Correos contract with API access and a Shopify shop on any plan.

1. **Open it.** Double-click `Open order-to-label.command` on a Mac, or run `python3 order_to_label.py`.
2. **Connect your shop.** Type your website and approve access in Shopify. There is no Shopify app to create.
3. **Paste your Correos keys** and contract numbers. Check the sender, because it goes on the labels.

You only do this once. After that, your paid orders are there each time you open it.

## Limits

- Mainland Spain and the Balearic Islands. Orders for the Canary Islands, Ceuta, Melilla and other countries are stopped.
- One parcel per order, up to 30 kg, and up to 50 labels in one file.
- Use it on one computer. Two computers do not share their records.
- It does not check that the street exists, or that the city matches the postcode.
- The tests also run on Windows, but nobody has used the app there yet.

## The code

Only Python's standard library, plain HTML and JavaScript, and a small Swift window for the Mac. To connect a real shop, the setup downloads Shopify's official tool.

| | |
|---|---|
| `order_to_label.py` | Starts the program |
| `app/shipping.py` | Ships one order, step by step, and never twice |
| `app/address.py` | Splits and checks addresses |
| `app/shopify.py`, `app/correos.py` | Talk to each service |
| `app/server.py`, `app/net.py` | The local web server, and safe calls to other servers |
| `app/desk.py`, `app/setup.py`, `app/demo.py` | The desk, the first setup and the made-up orders |
| `app/pages/` | The screens |
| `mac/` | The Mac app |
| `tests/` | `python3 -m unittest`, with no outside network, and the simulation |

<details>
<summary><b>Build the Mac app</b></summary>

With [uv](https://docs.astral.sh/uv) and Apple's command line tools (`xcode-select --install`), run `./mac/build.sh`. It makes `dist/order-to-label.app` and a zip for the same kind of Mac you build on, with macOS 13 or newer. It needs no Python to run.

The app is not signed with an Apple account, so on another Mac you must allow it once in System Settings, Privacy & Security. When you open a label, the app makes a copy for Preview and deletes it when you close the app.

</details>

---

Made by [Martin Rosende](https://github.com/martin-rosende), with help from AI (Claude, Codex and Gemini). Not affiliated with Correos or Shopify. MIT license. The Archivo font has [its own license](app/pages/archivo-LICENSE.txt).
