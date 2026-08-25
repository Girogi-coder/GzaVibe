# ── Add these to your app.py ──────────────────────────────────────────────────
# Assumes you have:
#   - db (SQLAlchemy)
#   - User model with: id, name, email, password, plan, plan_expires_at columns
#   - login_required decorator
#   - session['user_id'], session['user_name']
import os

import stripe
from datetime import datetime, timedelta

stripe.api_key = os.getenv('STRIPE_SECRET_KEY')

# Price IDs from your Stripe dashboard
STRIPE_PRICES = {
    'premium_monthly':      'price_XXXXXXXXXXXXXXXX',
    'premium_yearly':       'price_XXXXXXXXXXXXXXXX',
    'premium_plus_monthly': 'price_XXXXXXXXXXXXXXXX',
    'premium_plus_yearly':  'price_XXXXXXXXXXXXXXXX',
}

PLAN_NAMES = {
    'free':          'Free',
    'premium':       'Premium',
    'premium_plus':  'Premium Plus',
}


# ── Pricing page ──────────────────────────────────────────────────────────────
@app.route('/pricing')
def pricing():
    return render_template('pricing.html')


# ── Checkout — create Stripe session ─────────────────────────────────────────
@app.route('/checkout')
@login_required
def checkout():
    plan    = request.args.get('plan', 'premium')
    billing = request.args.get('billing', 'monthly')  # 'monthly' or 'yearly'

    if plan not in ('premium', 'premium_plus'):
        flash('Invalid plan selected.', 'error')
        return redirect(url_for('pricing'))

    price_key = f"{plan}_{billing}"
    price_id  = STRIPE_PRICES.get(price_key)

    if not price_id:
        flash('Plan not available.', 'error')
        return redirect(url_for('pricing'))

    user = db.session.get(User, session['user_id'])

    try:
        checkout_session = stripe.checkout.Session.create(
            customer_email=user.email,
            payment_method_types=['card'],
            line_items=[{'price': price_id, 'quantity': 1}],
            mode='subscription',
            success_url=url_for('checkout_success', _external=True) + '?session_id={CHECKOUT_SESSION_ID}',
            cancel_url=url_for('pricing', _external=True),
            metadata={
                'user_id': user.id,
                'plan':    plan,
                'billing': billing,
            }
        )
        return redirect(checkout_session.url, code=303)

    except stripe.error.StripeError as e:
        flash(f'Payment error: {str(e)}', 'error')
        return redirect(url_for('pricing'))


# ── Checkout success ───────────────────────────────────────────────────────────
@app.route('/checkout/success')
@login_required
def checkout_success():
    session_id = request.args.get('session_id')
    if not session_id:
        return redirect(url_for('home'))

    try:
        checkout_session = stripe.checkout.Session.retrieve(session_id)
        plan    = checkout_session.metadata.get('plan', 'premium')
        billing = checkout_session.metadata.get('billing', 'monthly')

        user = db.session.get(User, session['user_id'])
        user.plan = plan
        user.stripe_customer_id      = checkout_session.customer
        user.stripe_subscription_id  = checkout_session.subscription

        # Set expiry for reference (Stripe handles actual renewal)
        if billing == 'yearly':
            user.plan_expires_at = datetime.utcnow() + timedelta(days=365)
        else:
            user.plan_expires_at = datetime.utcnow() + timedelta(days=30)

        db.session.commit()

        # Update session
        session['plan'] = plan

        flash(f'🎉 Welcome to {PLAN_NAMES[plan]}! Enjoy your upgraded experience.', 'success')
        return render_template('checkout_success.html', plan=plan, billing=billing)

    except stripe.error.StripeError as e:
        flash(f'Could not verify payment: {str(e)}', 'error')
        return redirect(url_for('home'))


# ── Stripe webhook — keep plan in sync with Stripe ───────────────────────────
@app.route('/webhook/stripe', methods=['POST'])
def stripe_webhook():
    payload    = request.get_data(as_text=True)
    sig_header = request.headers.get('Stripe-Signature')
    webhook_secret = os.getenv('STRIPE_WEBHOOK_SECRET')

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, webhook_secret)
    except (ValueError, stripe.error.SignatureVerificationError):
        return jsonify({'error': 'Invalid payload'}), 400

    # Subscription cancelled or payment failed → downgrade to free
    if event['type'] in ('customer.subscription.deleted', 'invoice.payment_failed'):
        subscription = event['data']['object']
        customer_id  = subscription.get('customer')

        user = User.query.filter_by(stripe_customer_id=customer_id).first()
        if user:
            user.plan            = 'free'
            user.plan_expires_at = None
            db.session.commit()

    # Subscription renewed → extend expiry
    if event['type'] == 'invoice.payment_succeeded':
        invoice     = event['data']['object']
        customer_id = invoice.get('customer')

        user = User.query.filter_by(stripe_customer_id=customer_id).first()
        if user and user.plan != 'free':
            user.plan_expires_at = datetime.utcnow() + timedelta(days=30)
            db.session.commit()

    return jsonify({'status': 'ok'})


# ── Cancel subscription ───────────────────────────────────────────────────────
@app.route('/subscription/cancel', methods=['POST'])
@login_required
def cancel_subscription():
    user = db.session.get(User, session['user_id'])

    if not user.stripe_subscription_id:
        flash('No active subscription found.', 'error')
        return redirect(url_for('profile'))

    try:
        # Cancel at period end — user keeps access until expiry
        stripe.Subscription.modify(
            user.stripe_subscription_id,
            cancel_at_period_end=True
        )
        flash('Your subscription will cancel at the end of the billing period. You keep access until then.', 'info')

    except stripe.error.StripeError as e:
        flash(f'Could not cancel: {str(e)}', 'error')

    return redirect(url_for('profile'))


# ── Downgrade to free immediately ─────────────────────────────────────────────
@app.route('/subscription/downgrade', methods=['POST'])
@login_required
def downgrade():
    user = db.session.get(User, session['user_id'])

    if user.stripe_subscription_id:
        try:
            stripe.Subscription.cancel(user.stripe_subscription_id)
        except stripe.error.StripeError:
            pass

    user.plan                   = 'free'
    user.plan_expires_at        = None
    user.stripe_subscription_id = None
    db.session.commit()
    session['plan'] = 'free'

    flash('You have been moved to the Free plan.', 'info')
    return redirect(url_for('pricing'))
