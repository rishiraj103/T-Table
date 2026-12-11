from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import User


class UserSerializer(serializers.ModelSerializer):
    """The public shape of a user in API responses. Never includes the password."""

    class Meta:
        model = User
        fields = ["id", "email", "name", "email_verified", "date_joined"]
        read_only_fields = fields


class MeSerializer(serializers.ModelSerializer):
    """The logged-in user's own view of their account. Only `name` is editable."""

    has_password = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "name", "initials", "email_verified", "totp_enabled", "has_password", "date_joined"]
        read_only_fields = ["id", "email", "initials", "email_verified", "totp_enabled", "has_password", "date_joined"]

    def get_has_password(self, user):
        # False for people who only ever signed in with Google or GitHub.
        return user.has_usable_password()

    def validate_name(self, value):
        value = " ".join(value.split())
        if not value:
            raise serializers.ValidationError("Enter your name.")
        return value


class SignupSerializer(serializers.Serializer):
    """
    Validates sign-up input and creates the user.

    A serializer does two jobs: turning incoming JSON into validated Python
    data (validate_* methods run per field, then validate() for checks that
    need several fields), and creating or updating model instances (create()).
    """

    name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254)
    # write_only: accepted in requests, never echoed back in responses.
    # trim_whitespace=False: spaces are allowed and significant in passwords.
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)

    def validate_name(self, value):
        value = " ".join(value.split())  # collapse repeated spaces
        if not value:
            raise serializers.ValidationError("Enter your name.")
        return value

    def validate_email(self, value):
        email = value.strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return email

    def validate(self, attrs):
        # Run the AUTH_PASSWORD_VALIDATORS from settings: minimum length, too
        # common, all numeric, too similar to the name or email. They need an
        # unsaved user to compare against.
        user = User(email=attrs["email"], name=attrs["name"])
        try:
            validate_password(attrs["password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs

    def create(self, validated_data):
        # create_user hashes the password before saving.
        return User.objects.create_user(**validated_data)


class LoginSerializer(serializers.Serializer):
    """Only checks the input's shape; LoginView checks the credentials."""

    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(max_length=128, trim_whitespace=False)
    # The "Keep me signed in for 30 days" checkbox.
    remember = serializers.BooleanField(default=False)

    def validate_email(self, value):
        return value.strip().lower()
