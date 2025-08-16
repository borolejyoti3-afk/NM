from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
import stripe

from .models import Category, Product, CartItem, WishlistItem, Order, OrderItem
from .forms import RegisterForm, QuantityUpdateForm
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import login, authenticate, logout

# Set Stripe API key safely
stripe.api_key = getattr(settings, "STRIPE_SECRET_KEY", "12345")


# -------------------- Views --------------------

def home(request):
    categories = Category.objects.all()
    latest_products = Product.objects.order_by('-id')[:8]
    context = {'categories': categories, 'latest_products': latest_products}
    return render(request, 'shop/home.html', context)


def about(request):
    return render(request, 'shop/about.html')


def product_list(request, category_id):
    category = get_object_or_404(Category, id=category_id)
    products = Product.objects.filter(category=category)
    context = {'category': category, 'products': products}
    return render(request, 'shop/product_list.html', context)


def product_detail(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    context = {'product': product}
    return render(request, 'shop/product_detail.html', context)


# -------------------- Authentication --------------------

def register_view(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Registration successful.")
            return redirect('shop:home')
        else:
            messages.error(request, "Registration failed. Please check the errors.")
    else:
        form = RegisterForm()
    return render(request, 'shop/register.html', {'form': form})


def login_view(request):
    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            return redirect('shop:home')
        else:
            messages.error(request, "Invalid username or password.")
    else:
        form = AuthenticationForm()
    return render(request, 'shop/login.html', {'form': form})


def logout_view(request):
    logout(request)
    return redirect('shop:home')


# -------------------- Cart --------------------

@login_required
def cart_view(request):
    cart_items = CartItem.objects.filter(user=request.user)
    quantity_forms = {item.id: QuantityUpdateForm(initial={'quantity': item.quantity}) for item in cart_items}
    total = sum(item.product.price * item.quantity for item in cart_items)
    context = {'cart_items': cart_items, 'quantity_forms': quantity_forms, 'total': total}
    return render(request, 'shop/cart.html', context)


@login_required
def add_to_cart(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    cart_item, created = CartItem.objects.get_or_create(user=request.user, product=product)
    if not created:
        cart_item.quantity += 1
        cart_item.save()
    messages.success(request, f'Added {product.name} to cart.')
    return redirect('shop:cart')


@login_required
def update_cart_item(request, item_id):
    item = get_object_or_404(CartItem, id=item_id, user=request.user)
    if request.method == 'POST':
        form = QuantityUpdateForm(request.POST)
        if form.is_valid():
            item.quantity = form.cleaned_data['quantity']
            item.save()
            messages.success(request, 'Cart updated.')
    return redirect('shop:cart')


@login_required
def remove_cart_item(request, item_id):
    item = get_object_or_404(CartItem, id=item_id, user=request.user)
    item.delete()
    messages.success(request, 'Item removed from cart.')
    return redirect('shop:cart')


# -------------------- Wishlist --------------------

@login_required
def wishlist_view(request):
    wishlist_items = WishlistItem.objects.filter(user=request.user)
    return render(request, 'shop/wishlist.html', {'wishlist_items': wishlist_items})


@login_required
def add_to_wishlist(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    WishlistItem.objects.get_or_create(user=request.user, product=product)
    messages.success(request, f'Added {product.name} to wishlist.')
    return redirect('shop:wishlist')


@login_required
def remove_wishlist_item(request, item_id):
    item = get_object_or_404(WishlistItem, id=item_id, user=request.user)
    item.delete()
    messages.success(request, 'Item removed from wishlist.')
    return redirect('shop:wishlist')


# -------------------- Checkout --------------------

@login_required
def checkout(request):
    cart_items = CartItem.objects.filter(user=request.user)
    if not cart_items.exists():
        messages.error(request, 'Your cart is empty.')
        return redirect('shop:cart')

    total_amount = int(sum(item.product.price * item.quantity for item in cart_items) * 100)  # cents for Stripe

    if request.method == 'POST':
        full_name = request.POST.get('full_name', '').strip()
        email = request.POST.get('email', '').strip()
        address = request.POST.get('address', '').strip()
        city = request.POST.get('city', '').strip()
        postal_code = request.POST.get('postal_code', '').strip()
        country = request.POST.get('country', '').strip()

        if not all([full_name, email, address, city, postal_code, country]):
            messages.error(request, 'Please fill in all required fields.')
            context = {'cart_items': cart_items, 'total': total_amount / 100,
                       'full_name': full_name, 'email': email, 'address': address,
                       'city': city, 'postal_code': postal_code, 'country': country}
            return render(request, 'shop/checkout.html', context)

        try:
            intent = stripe.PaymentIntent.create(
                amount=total_amount,
                currency='usd',
                metadata={'user_id': request.user.id},
                receipt_email=email,
            )

            request.session['checkout_data'] = {
                'full_name': full_name,
                'email': email,
                'address': address,
                'city': city,
                'postal_code': postal_code,
                'country': country,
                'payment_intent_id': intent.id,
            }

            context = {
                'cart_items': cart_items,
                'total': total_amount / 100,
                'client_secret': intent.client_secret,
                'stripe_publishable_key': getattr(settings, "STRIPE_PUBLISHABLE_KEY", "12345"),
                'full_name': full_name,
                'email': email,
                'address': address,
                'city': city,
                'postal_code': postal_code,
                'country': country,
            }
            return render(request, 'shop/checkout.html', context)

        except Exception as e:
            messages.error(request, f'Payment initialization failed: {str(e)}')
            context = {'cart_items': cart_items, 'total': total_amount / 100,
                       'full_name': full_name, 'email': email, 'address': address,
                       'city': city, 'postal_code': postal_code, 'country': country}
            return render(request, 'shop/checkout.html', context)

    else:
        context = {'cart_items': cart_items, 'total': total_amount / 100}
        return render(request, 'shop/checkout.html', context)


@login_required
def checkout_success(request):
    checkout_data = request.session.get('checkout_data')
    if not checkout_data:
        messages.error(request, 'No checkout data found.')
        return redirect('shop:cart')

    payment_intent_id = checkout_data.get('payment_intent_id')
    try:
        intent = stripe.PaymentIntent.retrieve(payment_intent_id)
        if intent.status != 'succeeded':
            messages.error(request, 'Payment was not successful.')
            return redirect('shop:checkout')
    except Exception:
        messages.error(request, 'Could not verify payment status.')
        return redirect('shop:checkout')

    order = Order.objects.create(
        user=request.user,
        full_name=checkout_data['full_name'],
        email=checkout_data['email'],
        address=checkout_data['address'],
        city=checkout_data['city'],
        postal_code=checkout_data['postal_code'],
        country=checkout_data['country'],
        paid=True,
        stripe_payment_intent_id=payment_intent_id,
    )

    cart_items = CartItem.objects.filter(user=request.user)
    for item in cart_items:
        OrderItem.objects.create(
            order=order,
            product=item.product,
            price=item.product.price,
            quantity=item.quantity,
        )
    cart_items.delete()
    del request.session['checkout_data']

    messages.success(request, 'Payment successful! Your order has been placed.')
    return render(request, 'shop/checkout_success.html', {'order': order})
