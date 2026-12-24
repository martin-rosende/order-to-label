# order-to-label

A shipping desk for small Shopify shops in Spain. It catches bad addresses, makes the Correos label with your own contract, and adds the tracking code to Shopify.

![Fixing a wrong postcode and making a label in the demo](docs/demo.gif)

**Try it now.** You need Python 3.10 or newer. There is nothing to install and no keys to add.

```
python3 order_to_label.py --demo
```

The demo has seven made-up orders. One postcode is wrong, one street has no number, one needs customs papers, and one shipment gets no answer from Correos.

> Status: the demo and the tests work. The Correos and Shopify connections are written but not yet tested by this tool on a real order.

Unofficial project, not affiliated with Correos or Shopify.

## What it does

- **Checks every address before you pay.** The first two digits of a Spanish postcode are the province. If they do not match the order, you see it.
- **Splits the address for you.** Correos wants street, number and floor apart. You review the result and can change any field.
- **Makes one label or all the ready ones.** You always see what will be sent before you confirm.
- **Adds tracking to Shopify.** Shopify can email the customer.
- **Speaks Spanish and English.**

## Use it with your shop

You need a Correos contract with API access, and a Shopify shop.

1. In the Shopify Dev Dashboard, create an app for your own shop with the scopes `read_orders` and `write_merchant_managed_fulfillment_orders`. In its settings, ask for access to customer name, address, email and phone. Install it.
2. Run `python3 order_to_label.py setup`. It asks for your keys and tests both logins. It creates nothing.
3. Run `python3 order_to_label.py`.

**On the Shopify Basic plan,** Shopify hides customer names and addresses from your own apps. Copy the address from the order, paste it into the desk, and it fills in the fields.

## Why it is safe

- **It never makes a second label by itself.** A record is written before Correos is asked. If the answer is lost, the order is blocked until you look in your Correos account.
- **It continues where it stopped.** If the shipment exists but the label or the tracking failed, only the missing step runs again.
- **It checks the order again before paying.** If somebody shipped, changed or cancelled it, the tool stops.
- **Your keys stay on your computer.** They are in `~/.order-to-label/.env`, outside this folder, and on Mac and Linux only your user can read them. There is no server in the middle.
- **Other websites cannot use it.** The page answers only on your computer, with a new key each time it opens.
- **It cannot change products, prices or customers.** The app has no permission for that.

## Limits

- Mainland Spain and the Balearic Islands only. The rest of the EU comes next. The Canary Islands, Ceuta, Melilla and countries outside the EU need customs papers, so those orders are stopped.
- One parcel per order, up to 30 kg.
- Use it on one computer. Two computers do not share their records.
- It does not check that the street exists.
- Labels contain customer data and stay in `~/.order-to-label/shipments` until you delete them.

## How the code is organised

| File | Job |
|---|---|
| `address.py` | Splits and checks addresses |
| `shopify.py`, `correos.py` | Talk to each service |
| `shipping.py` | Ships one order, step by step, and never twice |
| `desk.py`, `desk.html` | The local page |
| `demo.py` | Made-up orders and a fake Correos |

Run the tests with `python3 -m unittest`. They use no network.

Built with help from AI (Claude, Codex and Gemini). MIT license.
