# order-to-label

A shipping desk for small Shopify shops in Spain. It catches bad addresses, makes the Correos label with your own contract, and adds the tracking code to Shopify.

![The short intro, then fixing a wrong postcode and making a label in the demo](docs/demo.gif)

**Try it now.** You need Python 3.9 or newer. There is nothing to install and no keys to add.

```
python3 order_to_label.py --demo
```

A short intro shows what it does. Then the demo has seven made-up orders. One postcode is wrong, one street has no number, one needs customs papers, and one shipment gets no answer from Correos.

> Status: the demo and the tests work. Reading real orders from Shopify works, also on the Basic plan. Making a real Correos label, printing several labels in one file and adding tracking are written, but not yet tested on a real order.

Unofficial project, not affiliated with Correos or Shopify.

## What it does

- **Checks every address before you pay.** The first two digits of a Spanish postcode are the province. If they do not match the order, you see it, and one click fixes the province when the city agrees with the postcode.
- **Splits the address for you.** Correos wants street, number and floor apart. You review the result and can change any field.
- **Fills in the weight.** If Shopify has no weight, it uses your usual weight per item and marks it as estimated. If you correct it, it remembers it for the next order with the same product and quantity.
- **Makes one label or all the ready ones.** You always see what will be sent before you confirm. Then you open all the labels in one file and print them together.
- **Shows what goes in each box.** You can tick the items while you pack, and you see the note of the order and the shipping the customer chose.
- **Looks for new orders by itself.** You can leave the page open all day.
- **Adds tracking to Shopify.** Shopify can email the customer.
- **Speaks Spanish and English.**

## Use it with your shop

You need a Correos contract with API access and a Shopify shop on any plan.

1. **Open it.** Double-click `Open order-to-label.command` on a Mac, or run `python3 order_to_label.py`. You can also build a Mac app with its own window that needs no Python (see below).
2. **Connect your shop.** Type your website and approve access in Shopify. It finds your shop and copies your sender address and public email. Check them before you save, because they go on the labels. There is no Shopify app to create. If something is missing, it downloads Shopify's official tool and Node.js for you.
3. **Paste your Correos keys** and contract numbers.

That is all, and you only do it once. After that, your paid orders are there each time you open it, with the address and weight filled in. Press **Create the ready labels** and confirm.

To change something later, press **Settings**. To see the intro again, press **How it works**. To close it, press **Quit**. If you open it twice, you get the same page again.

## Why it is safe

- **It never makes a second label by itself.** A record is written before Correos is asked. If the answer is lost, the order is blocked until you look in your Correos account.
- **An old tab cannot ship.** If you use two tabs, the one that is out of date is refused.
- **It continues where it stopped.** If the shipment exists but the label or the tracking failed, only the missing step runs again.
- **It checks the order again before paying.** If somebody shipped, changed or cancelled it, the tool stops.
- **Your keys stay on your computer.** They are in `~/.order-to-label/.env`, outside this folder, and on Mac and Linux only your user can read them. There is no server in the middle.
- **It tells you if the address changed after you paid.** The label has the old one, so you can decide before you finish.
- **Other websites cannot use it.** The page answers only on your computer, with a new key each time it opens.
- **It cannot change products, prices or customers.** You approve two permissions: read orders, and add shipments to them.

## How it never pays twice

Each order has one small record on disk. It is written before Correos is asked, and it only moves forward.

```mermaid
stateDiagram-v2
    [*] --> sending: the record is saved, then Correos is asked
    sending --> created: Correos gives a tracking code
    created --> labelled: the PDF is saved
    labelled --> done: Shopify has the code
    sending --> [*]: Correos rejects the data, or you looked and it is not there
```

If the program closes at any point, the record says what is left to do. A simulation with 160,000 random actions (lost answers, crashes, a full disk, double clicks) made no second shipment and lost no tracking code.

## Limits

- Mainland Spain and the Balearic Islands only. The rest of the EU comes next. The Canary Islands, Ceuta, Melilla and countries outside the EU need customs papers, so those orders are stopped.
- One parcel per order, up to 30 kg.
- Use it on one computer. Two computers do not share their records.
- On Linux, another user of the same computer could see the key of the page while the browser opens.
- It does not check that the street exists, or that the city matches the postcode.
- Shopify decides how long its login lasts. If it expires, a button opens the login again.
- "Open the labels together" takes up to 50 labels.
- Labels contain customer data and stay in `~/.order-to-label/shipments`. Labels of finished orders are deleted after 30 days, the next time you open the program. Correos can print them again. The Mac app also makes a copy to open it in Preview, and deletes it when you close the app.

## How the code is organised

| File | Job |
|---|---|
| `order_to_label.py` | Starts the program and changes between screens |
| `server.py`, `net.py` | The local web server, and safe calls to other servers |
| `address.py` | Splits and checks addresses |
| `shopify.py`, `correos.py` | Talk to each service |
| `shipping.py` | Ships one order, step by step, and never twice |
| `desk.py`, `pages/desk.html` | The shipping desk |
| `setup.py`, `pages/setup.html` | The first-time setup |
| `pages/intro.html` | The short intro |
| `demo.py` | Made-up orders and a fake Correos |
| `mac/window.swift` | The window of the Mac app |

Run the tests with `python3 -m unittest`. They use no network.

## Build the Mac app

With [uv](https://docs.astral.sh/uv) and Apple's command line tools (`xcode-select --install`), run `./mac/build.sh`. It makes `dist/order-to-label.app` and a zip, for the same kind of Mac you build on (Apple silicon or Intel), with macOS 13 or newer. The app is not signed with an Apple account, so on another Mac you must allow it once in System Settings, Privacy & Security.

Built with help from AI (Claude, Codex and Gemini). MIT license. The Archivo font has its own license, in `pages/archivo-LICENSE.txt`.
